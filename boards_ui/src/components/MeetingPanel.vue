<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { call } from '../api.js'
import { useRoute, useRouter } from 'vue-router'
import { activeRecorder, createRecorder, formatDuration } from '../recorder.js'

const props = defineProps({ name: String, autostart: Boolean })
const emit = defineEmits(['close', 'changed', 'show-people'])

const m = ref(null)
const error = ref('')
const busy = ref(false)
const router = useRouter()
const route = useRoute()
const rec = ref(activeRecorder(props.name)) // recorder for this tab, when recording here
const finishing = ref(false)
const showTranscript = ref(false)
const userQuery = ref('')
const userResults = ref([])
let poll = null

const STEPS = [
  { key: 'Recording', label: 'Recording' },
  { key: 'Transcribing', label: 'Transcribing' },
  { key: 'Processing', label: 'Updating tasks' },
  { key: 'Completed', label: 'Done' },
]
const stepIndex = computed(() => STEPS.findIndex((s) => s.key === m.value?.status))
const recordingHere = computed(() => rec.value?.state.recording)
const working = computed(() => ['Transcribing', 'Processing'].includes(m.value?.status))
const created = computed(() => (m.value?.actions || []).filter((a) => a.action === 'created'))
const changed = computed(() => (m.value?.actions || []).filter((a) => a.action !== 'created'))

async function load() {
  try {
    const prev = m.value?.status
    m.value = await call('get_meeting', { name: props.name })
    error.value = ''
    if (prev && prev !== m.value.status) emit('changed')
  } catch (e) {
    error.value = e.message
  }
  schedule()
}

function schedule() {
  clearTimeout(poll)
  const s = m.value?.status
  if (s === 'Completed' || s === 'Failed' || s === 'Draft' || s === 'Review') return
  poll = setTimeout(load, recordingHere.value ? 30000 : 5000)
}

async function startRecording() {
  error.value = ''
  const r = createRecorder(props.name, {
    startSeq: m.value?.next_seq || 0,
    onServerFinished: () => {
      error.value = 'The server already finished this meeting, so recording stopped.'
      load()
    },
  })
  try {
    await r.start()
    rec.value = r
  } catch (e) {
    error.value = `Microphone not available: ${e.message}`
  }
}

async function stopAndProcess() {
  finishing.value = true
  try {
    if (rec.value) {
      const ok = await rec.value.stop()
      if (!ok) {
        error.value =
          'Some audio is still uploading. Keep this tab open until it finishes; if it cannot, the server will process what it has in about 10 minutes.'
        return
      }
    }
    m.value = await call('finish_meeting', { name: props.name })
    emit('changed')
    schedule()
  } catch (e) {
    error.value = e.message
  } finally {
    finishing.value = false
  }
}

async function retry(retranscribe = 0) {
  busy.value = true
  try {
    m.value = await call('retry_meeting', { name: props.name, retranscribe })
    schedule()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function discard(task) {
  if (!confirm('Cancel this task?')) return
  try {
    m.value = await call('discard_task', { name: props.name, task })
    emit('changed')
  } catch (e) {
    error.value = e.message
  }
}

async function saveAttendees(users) {
  try {
    m.value = await call('set_attendees', { name: props.name, users })
  } catch (e) {
    error.value = e.message
  }
}

function removeAttendee(user) {
  saveAttendees(m.value.attendees.map((a) => a.user).filter((u) => u !== user))
}

let searchTimer = null
function searchUsers() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(async () => {
    userResults.value = userQuery.value.trim() ? await call('search_users', { txt: userQuery.value.trim() }) : []
  }, 200)
}

function addAttendee(user) {
  userQuery.value = ''
  userResults.value = []
  const users = m.value.attendees.map((a) => a.user)
  if (!users.includes(user)) saveAttendees([...users, user])
}

function close() {
  // Closing the panel does not stop a running recording; reopening it shows the same timer.
  emit('close')
}

onMounted(async () => {
  await load()
  if (props.autostart) {
    const query = { ...route.query }
    delete query.record
    router.replace({ query })
    if (m.value?.status === 'Recording' && !rec.value) startRecording()
  }
})
onBeforeUnmount(() => clearTimeout(poll))
</script>

<template>
  <!-- A side drawer, not a modal: the board stays usable next to a running meeting. -->
  <div class="fixed inset-y-0 right-0 z-40 flex w-full max-w-md">
    <div class="flex h-full w-full flex-col border-l border-gray-200 bg-white shadow-2xl">
      <div class="flex items-start gap-3 border-b border-gray-200 px-6 py-4">
        <div class="min-w-0 flex-1">
          <div class="truncate text-base font-semibold text-gray-900">{{ m?.title || 'Meeting' }}</div>
          <a :href="`/desk/meeting-note/${name}`" target="_blank" class="text-xs text-gray-400 hover:text-gray-700">{{ name }}</a>
        </div>
        <button class="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" @click="close">✕</button>
      </div>

      <div v-if="m" class="flex-1 space-y-6 overflow-y-auto px-6 py-5">
        <!-- Progress -->
        <ol v-if="m.status !== 'Failed'" class="flex items-center gap-2 text-xs">
          <li v-for="(s, i) in STEPS" :key="s.key" class="flex items-center gap-2">
            <span
              class="flex h-6 items-center rounded-full px-2.5"
              :class="i < stepIndex ? 'bg-green-50 text-green-700' : i === stepIndex ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-400'"
            >
              {{ i < stepIndex ? '✓ ' : '' }}{{ s.label }}
            </span>
            <span v-if="i < STEPS.length - 1" class="text-gray-300">—</span>
          </li>
        </ol>

        <p v-if="error" class="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{{ error }}</p>

        <!-- Recording -->
        <section v-if="m.status === 'Recording'" class="rounded-xl border border-gray-200 p-6 text-center">
          <template v-if="recordingHere">
            <div class="flex items-center justify-center gap-2 text-sm font-medium text-red-600">
              <span class="h-2.5 w-2.5 animate-pulse rounded-full bg-red-600"></span> Recording
            </div>
            <div class="mt-2 font-mono text-5xl tabular-nums text-gray-900">{{ formatDuration(rec.state.elapsed) }}</div>
            <div class="mt-2 text-xs text-gray-500">
              <span v-if="rec.state.offline" class="text-amber-600">Offline — audio is kept and will upload when back online.</span>
              <span v-else>Saved to server every minute · no time limit</span>
              <span v-if="rec.state.pending"> · {{ rec.state.pending }} waiting to upload</span>
            </div>
            <button
              class="mt-6 rounded-full bg-red-600 px-8 py-3 text-base font-medium text-white hover:bg-red-700 disabled:opacity-50"
              :disabled="finishing"
              @click="stopAndProcess"
            >
              {{ finishing ? 'Saving audio…' : '■ Stop & process' }}
            </button>
          </template>
          <template v-else>
            <p class="text-sm text-gray-600">
              <template v-if="m.segments_received">
                {{ m.segments_received }} minute(s) of audio are already saved. This tab is not recording.
              </template>
              <template v-else>Ready to record.</template>
            </p>
            <div class="mt-4 flex justify-center gap-3">
              <button class="rounded-full bg-gray-900 px-6 py-2.5 text-sm font-medium text-white hover:bg-gray-700" @click="startRecording">
                ● {{ m.segments_received ? 'Continue recording' : 'Start recording' }}
              </button>
              <button
                v-if="m.segments_received"
                class="rounded-full border border-gray-300 px-6 py-2.5 text-sm text-gray-700 hover:bg-gray-50"
                :disabled="finishing"
                @click="stopAndProcess"
              >
                Finish &amp; process
              </button>
            </div>
          </template>
        </section>

        <!-- Server working -->
        <section v-if="working" class="rounded-xl bg-amber-50 p-5 text-sm text-amber-900">
          <div class="font-medium">
            {{ m.status === 'Transcribing' ? 'Transcribing the recording…' : 'Updating tasks from the discussion…' }}
          </div>
          <p class="mt-1 text-amber-800">
            This runs on the server. You can close this window or shut down your computer — the board will be updated
            when it finishes.
          </p>
        </section>

        <!-- Failed -->
        <section v-if="m.status === 'Failed'" class="rounded-xl bg-red-50 p-5 text-sm text-red-800">
          <div class="font-medium">Processing failed</div>
          <p class="mt-1 whitespace-pre-wrap">{{ m.error }}</p>
          <div class="mt-4 flex gap-3">
            <button class="rounded-full bg-red-600 px-5 py-2 text-white hover:bg-red-700 disabled:opacity-50" :disabled="busy" @click="retry(0)">
              Retry
            </button>
            <button
              v-if="m.transcript && m.has_audio"
              class="rounded-full border border-red-300 px-5 py-2 hover:bg-red-100"
              :disabled="busy"
              @click="retry(1)"
            >
              Retry from audio
            </button>
          </div>
        </section>

        <!-- Old-style meetings that were never processed -->
        <section v-if="['Draft', 'Review'].includes(m.status) && (m.has_audio || m.transcript)" class="text-sm">
          <button class="rounded-full bg-gray-900 px-5 py-2 text-white hover:bg-gray-700 disabled:opacity-50" :disabled="busy" @click="retry(0)">
            Process this meeting
          </button>
        </section>

        <!-- Attendees -->
        <section>
          <div class="mb-2 flex items-center justify-between">
            <h3 class="text-xs font-medium uppercase tracking-wide text-gray-500">Attendees</h3>
            <button
              v-if="m.attendees.length"
              class="text-xs text-gray-500 underline hover:text-gray-900"
              @click="emit('show-people', m.attendees.map((a) => a.user))"
            >
              Show their tasks on the board
            </button>
          </div>
          <div class="flex flex-wrap gap-2">
            <span
              v-for="a in m.attendees"
              :key="a.user"
              class="flex items-center gap-1 rounded-full bg-gray-100 py-1 pl-3 pr-2 text-sm text-gray-800"
            >
              {{ a.full_name }}
              <button v-if="m.can_write" class="text-gray-400 hover:text-gray-700" @click="removeAttendee(a.user)">×</button>
            </span>
          </div>
          <div v-if="m.can_write" class="relative mt-2">
            <input
              v-model="userQuery"
              placeholder="Add someone…"
              class="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-gray-400 focus:outline-none"
              @input="searchUsers"
            />
            <div v-if="userResults.length" class="absolute z-10 mt-1 w-full rounded-lg border border-gray-200 bg-white shadow">
              <button
                v-for="u in userResults"
                :key="u.name"
                class="block w-full px-3 py-2 text-left text-sm hover:bg-gray-50"
                @click="addAttendee(u.name)"
              >
                {{ u.full_name }} <span class="text-gray-400">{{ u.name }}</span>
              </button>
            </div>
          </div>
          <p class="mt-1 text-xs text-gray-400">Used to work out who said what.</p>
        </section>

        <!-- Results -->
        <section v-if="m.summary">
          <h3 class="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">Summary</h3>
          <p class="whitespace-pre-wrap text-sm leading-relaxed text-gray-800">{{ m.summary }}</p>
        </section>

        <section v-if="created.length">
          <h3 class="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">New tasks ({{ created.length }})</h3>
          <ul class="divide-y divide-gray-100 rounded-lg border border-gray-200">
            <li v-for="a in created" :key="a.task" class="flex items-center gap-3 px-3 py-2 text-sm">
              <a :href="`/desk/task/${a.task}`" target="_blank" class="min-w-0 flex-1 truncate text-gray-900 hover:underline"
                :class="a.task_status === 'Cancelled' ? 'text-gray-400 line-through' : ''">
                {{ a.subject || a.task }}
              </a>
              <button
                v-if="m.can_write && a.task_status !== 'Cancelled'"
                class="text-xs text-gray-400 hover:text-red-600"
                @click="discard(a.task)"
              >
                Discard
              </button>
            </li>
          </ul>
        </section>

        <section v-if="changed.length">
          <h3 class="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">Updated tasks ({{ changed.length }})</h3>
          <ul class="divide-y divide-gray-100 rounded-lg border border-gray-200">
            <li v-for="(a, i) in changed" :key="i" class="px-3 py-2 text-sm">
              <a :href="`/desk/task/${a.task}`" target="_blank" class="text-gray-900 hover:underline">{{ a.subject || a.task }}</a>
              <span class="ml-2 rounded bg-gray-100 px-1.5 text-xs text-gray-500">{{ a.action }}</span>
              <p v-if="a.note" class="mt-0.5 text-xs text-gray-500">{{ a.note }}</p>
            </li>
          </ul>
        </section>

        <p v-if="m.status === 'Completed' && !m.actions.length" class="text-sm text-gray-500">No task changes came out of this meeting.</p>

        <section v-if="m.transcript">
          <button class="text-xs font-medium uppercase tracking-wide text-gray-500 hover:text-gray-800" @click="showTranscript = !showTranscript">
            {{ showTranscript ? '▾' : '▸' }} Transcript
          </button>
          <pre v-if="showTranscript" class="mt-2 max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg bg-gray-50 p-3 text-xs text-gray-700">{{ m.transcript }}</pre>
        </section>
      </div>
      <div v-else class="p-6 text-sm text-gray-500">{{ error || 'Loading…' }}</div>
    </div>
  </div>
</template>
