// Segmenting meeting recorder.
//
// The microphone stream stays open for the whole meeting, but a new
// MediaRecorder is started every SEGMENT_MS. Each segment is therefore a
// complete, playable file that is uploaded as soon as it closes. If the
// computer dies, the server already has everything except the current
// minute, and it finishes the meeting on its own.
//
// There is no length limit: a three-hour meeting is just 180 segments. The
// server stitches them and splits into 55-minute chunks for transcription.

import { reactive } from 'vue'
import { postForm } from './api.js'

const SEGMENT_MS = 60 * 1000
const MAX_BACKOFF_MS = 30 * 1000

function pickMime() {
  const options = [
    ['audio/webm;codecs=opus', 'webm'],
    ['audio/webm', 'webm'],
    ['audio/ogg;codecs=opus', 'ogg'],
    ['audio/mp4', 'm4a'],
  ]
  for (const [mime, ext] of options) {
    if (window.MediaRecorder && MediaRecorder.isTypeSupported(mime)) return { mime, ext }
  }
  return { mime: '', ext: 'webm' }
}

// One live recorder per meeting for this tab, so closing and reopening the
// panel picks the running recording back up instead of starting a second one.
const active = new Map()

export function activeRecorder(meetingName) {
  return active.get(meetingName) || null
}

export function createRecorder(meetingName, { startSeq = 0, onServerFinished } = {}) {
  const state = reactive({
    recording: false,
    elapsed: 0, // seconds recorded in this browser session
    pending: 0, // segments waiting to upload
    uploaded: 0,
    offline: false,
    error: '',
  })

  const { mime, ext } = pickMime()
  let stream = null
  let recorder = null
  let segmentTimer = null
  let clock = null
  let startedAt = 0
  let seq = startSeq
  let wakeLock = null
  const queue = [] // [{ seq, blob }]
  let draining = null
  let stopped = false

  function startSegment() {
    const chunks = []
    const current = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : {})
    const mySeq = seq++
    current.ondataavailable = (e) => {
      if (e.data && e.data.size) chunks.push(e.data)
    }
    current.onstop = () => {
      if (chunks.length) {
        queue.push({ seq: mySeq, blob: new Blob(chunks, { type: mime || 'audio/webm' }) })
        state.pending = queue.length
        drain()
      }
    }
    current.start()
    recorder = current
  }

  function rotate() {
    if (!state.recording) return
    const old = recorder
    startSegment() // start the next one first so the gap is as small as possible
    old.stop()
  }

  async function uploadOne(item) {
    const result = await postForm('upload_segment', { name: meetingName, seq: item.seq }, item.blob, `segment.${ext}`)
    if (result && result.accepted === false) {
      // Server already moved on (e.g. we were offline too long). Stop recording.
      stopTracks()
      state.recording = false
      queue.length = 0
      onServerFinished && onServerFinished(result.status)
    }
  }

  function drain() {
    if (draining) return draining
    draining = (async () => {
      let backoff = 1000
      while (queue.length) {
        try {
          await uploadOne(queue[0])
          queue.shift()
          state.uploaded += 1
          state.pending = queue.length
          state.offline = false
          backoff = 1000
        } catch (err) {
          state.offline = true
          state.error = err.message
          await new Promise((r) => setTimeout(r, backoff))
          backoff = Math.min(backoff * 2, MAX_BACKOFF_MS)
        }
      }
      draining = null
    })()
    return draining
  }

  function stopTracks() {
    clearInterval(segmentTimer)
    clearInterval(clock)
    if (stream) stream.getTracks().forEach((t) => t.stop())
    if (wakeLock) wakeLock.release().catch(() => {})
    wakeLock = null
    active.delete(meetingName)
    window.removeEventListener('beforeunload', guard)
  }

  function guard(e) {
    if (state.recording || queue.length) {
      e.preventDefault()
      e.returnValue = ''
    }
  }

  async function start() {
    state.error = ''
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
    })
    stopped = false
    state.recording = true
    active.set(meetingName, api)
    startedAt = Date.now()
    startSegment()
    segmentTimer = setInterval(rotate, SEGMENT_MS)
    clock = setInterval(() => (state.elapsed = Math.floor((Date.now() - startedAt) / 1000)), 1000)
    window.addEventListener('beforeunload', guard)
    try {
      wakeLock = await navigator.wakeLock?.request('screen')
    } catch {
      wakeLock = null
    }
  }

  // Stops recording and waits until every segment is on the server.
  // Resolves false if the uploads could not finish within `timeoutMs`.
  async function stop(timeoutMs = 60000) {
    if (!state.recording) return true
    stopped = true
    state.recording = false
    await new Promise((resolve) => {
      recorder.addEventListener('stop', resolve, { once: true })
      recorder.stop()
    })
    stopTracks()
    window.addEventListener('beforeunload', guard)
    const done = drain().then(() => true)
    const timeout = new Promise((r) => setTimeout(() => r(false), timeoutMs))
    const ok = await Promise.race([done, timeout])
    if (ok) window.removeEventListener('beforeunload', guard)
    return ok
  }

  const api = { state, start, stop }
  return api
}

export function formatDuration(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`
}
