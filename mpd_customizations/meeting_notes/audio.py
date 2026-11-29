"""Audio handling for Meeting Notes.

The browser records in short segments and uploads each one as it finishes, so a
crash loses at most one segment. On the server we:

  1. stitch the segments into one mono 16 kHz MP3 (kept as the meeting's audio_file),
  2. cut that into CHUNK_SECONDS pieces (Sarvam's batch STT has a 1-hour limit per file),
  3. send every chunk in one Sarvam job, and
  4. merge the diarized results back into one transcript on a single timeline.

ffmpeg comes from the imageio-ffmpeg wheel, so the server image needs no system package.
"""

import json
import os
import shutil
import subprocess
import tempfile

import frappe
from frappe import _

CHUNK_SECONDS = 55 * 60
SEGMENT_PREFIX = "mnseg-"
SAMPLE_RATE = "16000"


# ─── segments ────────────────────────────────────────────────────────────────


def segment_file_name(meeting_note_name, seq, ext="webm"):
	return f"{SEGMENT_PREFIX}{meeting_note_name}-{int(seq):05d}.{ext}"


def list_segments(meeting_note_name):
	return frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": "Meeting Note",
			"attached_to_name": meeting_note_name,
			"file_name": ["like", f"{SEGMENT_PREFIX}%"],
		},
		fields=["name", "file_name", "file_url"],
		order_by="file_name asc",
	)


def save_segment(meeting_note_name, seq, content, ext="webm"):
	"""Store one uploaded segment. Re-uploading the same seq is a no-op."""
	file_name = segment_file_name(meeting_note_name, seq, ext)
	if frappe.db.exists(
		"File",
		{
			"attached_to_doctype": "Meeting Note",
			"attached_to_name": meeting_note_name,
			"file_name": file_name,
		},
	):
		return file_name
	frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_name,
			"attached_to_doctype": "Meeting Note",
			"attached_to_name": meeting_note_name,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)
	return file_name


# ─── ffmpeg helpers ──────────────────────────────────────────────────────────


def ffmpeg_exe():
	import imageio_ffmpeg

	return imageio_ffmpeg.get_ffmpeg_exe()


def merge_to_mp3(input_paths, out_path):
	"""Decode each input to raw PCM and feed it to a single MP3 encoder.

	Every MediaRecorder segment is its own WebM file with its own header, so
	plain concatenation does not work. Decoding to PCM and re-encoding once is
	simple and tolerant of bad segments: a segment that fails to decode is
	skipped and reported instead of breaking the whole meeting.
	"""
	exe = ffmpeg_exe()
	encoder = subprocess.Popen(
		[
			exe,
			"-hide_banner",
			"-loglevel",
			"error",
			"-y",
			"-f",
			"s16le",
			"-ar",
			SAMPLE_RATE,
			"-ac",
			"1",
			"-i",
			"pipe:0",
			"-b:a",
			"32k",
			out_path,
		],
		stdin=subprocess.PIPE,
		stderr=subprocess.PIPE,
	)
	skipped = []
	try:
		for path in input_paths:
			decoder = subprocess.run(
				[
					exe,
					"-hide_banner",
					"-loglevel",
					"error",
					"-i",
					path,
					"-vn",
					"-f",
					"s16le",
					"-ar",
					SAMPLE_RATE,
					"-ac",
					"1",
					"pipe:1",
				],
				capture_output=True,
			)
			if decoder.returncode != 0 or not decoder.stdout:
				skipped.append(os.path.basename(path))
				continue
			encoder.stdin.write(decoder.stdout)
	finally:
		encoder.stdin.close()
		err = encoder.stderr.read().decode(errors="replace")
		encoder.wait()
	if encoder.returncode != 0:
		frappe.throw(_("Could not encode meeting audio: {0}").format(err[-500:]))
	if len(skipped) == len(input_paths):
		frappe.throw(_("None of the recorded audio segments could be decoded."))
	return skipped


def split_chunks(in_path, out_dir, chunk_seconds=CHUNK_SECONDS):
	"""Cut audio into chunk_seconds pieces. Returns sorted chunk paths."""
	os.makedirs(out_dir, exist_ok=True)
	pattern = os.path.join(out_dir, "chunk%03d.mp3")
	result = subprocess.run(
		[
			ffmpeg_exe(),
			"-hide_banner",
			"-loglevel",
			"error",
			"-y",
			"-i",
			in_path,
			"-vn",
			"-ac",
			"1",
			"-ar",
			SAMPLE_RATE,
			"-b:a",
			"32k",
			"-f",
			"segment",
			"-segment_time",
			str(chunk_seconds),
			"-reset_timestamps",
			"1",
			pattern,
		],
		capture_output=True,
	)
	if result.returncode != 0:
		frappe.throw(
			_("Could not split meeting audio: {0}").format(result.stderr.decode(errors="replace")[-500:])
		)
	return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.startswith("chunk"))


def probe_duration(path):
	"""Duration in whole seconds, read from ffmpeg's decode stats."""
	result = subprocess.run(
		[ffmpeg_exe(), "-hide_banner", "-i", path, "-f", "null", "-"], capture_output=True
	)
	seconds = 0
	for line in result.stderr.decode(errors="replace").splitlines():
		if "time=" in line:
			stamp = line.split("time=")[-1].split()[0]
			try:
				h, m, s = stamp.split(":")
				seconds = int(h) * 3600 + int(m) * 60 + float(s)
			except ValueError:
				pass
	return int(seconds)


# ─── reading stored files ────────────────────────────────────────────────────


def read_file_bytes(file_url):
	if "generate_file" in file_url or "frappe_s3_attachment" in file_url:
		from frappe_s3_attachment.files import key_from_url, read_s3_bytes

		s3_key = key_from_url(file_url)
		if not s3_key:
			frappe.throw(f"Cannot parse S3 key from audio URL: {file_url}")
		return read_s3_bytes(s3_key)

	with open(frappe.get_site_path(file_url.lstrip("/")), "rb") as f:
		return f.read()


def _write_tmp(tmp_dir, name, content):
	path = os.path.join(tmp_dir, name)
	with open(path, "wb") as f:
		f.write(content)
	return path


# ─── main entry: build audio + transcript ────────────────────────────────────


def prepare_audio(doc, tmp_dir):
	"""Return the path of one MP3 holding the whole meeting.

	Uses the uploaded segments when present (and stores the merged file as
	doc.audio_file, then deletes the segments). Falls back to doc.audio_file
	for meetings recorded the old way or uploaded as a single file.
	"""
	segments = list_segments(doc.name)
	full_path = os.path.join(tmp_dir, "full.mp3")

	if segments:
		seg_dir = os.path.join(tmp_dir, "segments")
		os.makedirs(seg_dir)
		paths = [_write_tmp(seg_dir, s.file_name, read_file_bytes(s.file_url)) for s in segments]
		skipped = merge_to_mp3(paths, full_path)

		with open(full_path, "rb") as f:
			merged = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": f"meeting-{doc.name}.mp3",
					"attached_to_doctype": "Meeting Note",
					"attached_to_name": doc.name,
					"attached_to_field": "audio_file",
					"is_private": 1,
					"content": f.read(),
				}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Meeting Note", doc.name, "audio_file", merged.file_url)
		doc.audio_file = merged.file_url
		frappe.db.commit()

		for s in segments:
			frappe.delete_doc("File", s.name, ignore_permissions=True, force=True)
		frappe.db.commit()
		if skipped:
			frappe.log_error(f"Skipped undecodable segments: {skipped}", f"Meeting Note {doc.name} audio")
		return full_path

	if not doc.audio_file:
		frappe.throw(_("No audio was recorded for this meeting."))

	src = _write_tmp(tmp_dir, "source" + os.path.splitext(doc.audio_file)[1], read_file_bytes(doc.audio_file))
	merge_to_mp3([src], full_path)
	return full_path


def transcribe(doc):
	"""Build the meeting audio, transcribe it in 55-minute chunks, return transcript text."""
	from sarvamai import SarvamAI

	api_key = os.environ.get("SARVAM_API_KEY") or frappe.conf.get("sarvam_api_key")
	if not api_key:
		frappe.throw(
			_(
				"Sarvam API key not configured. Set env var SARVAM_API_KEY or run: bench set-config sarvam_api_key YOUR_KEY"
			)
		)

	tmp_dir = tempfile.mkdtemp(prefix=f"mn-{doc.name}-")
	try:
		full_path = prepare_audio(doc, tmp_dir)
		duration = probe_duration(full_path)
		frappe.db.set_value("Meeting Note", doc.name, "duration_seconds", duration)
		frappe.db.commit()

		chunks = split_chunks(full_path, os.path.join(tmp_dir, "chunks"))
		if not chunks:
			frappe.throw(_("The recording is empty."))

		client = SarvamAI(api_subscription_key=api_key)
		job = client.speech_to_text_job.create_job(
			model="saaras:v4", language_code="unknown", with_diarization=True, mode="codemix"
		)
		job.upload_files(chunks)
		job.start()
		# Sarvam processes the files of one job in parallel; allow generous time per chunk.
		job.wait_until_complete(poll_interval=15, timeout=1200 + 600 * len(chunks))
		if job.is_failed():
			frappe.throw(_("Sarvam transcription job failed."))

		out_dir = os.path.join(tmp_dir, "out")
		job.download_outputs(out_dir)

		results = {}
		for fname in os.listdir(out_dir):
			if fname.endswith(".json"):
				with open(os.path.join(out_dir, fname)) as f:
					results[fname[: -len(".json")]] = json.load(f)

		missing = [os.path.basename(c) for c in chunks if os.path.basename(c) not in results]
		if missing:
			frappe.throw(_("Sarvam returned no transcript for: {0}").format(", ".join(missing)))

		return merge_transcripts([results[os.path.basename(c)] for c in chunks])
	finally:
		shutil.rmtree(tmp_dir, ignore_errors=True)


def merge_transcripts(chunk_results, chunk_seconds=CHUNK_SECONDS):
	"""Merge per-chunk Sarvam outputs into one transcript.

	Diarization labels are only consistent within one chunk, so with several
	chunks speakers are named "<chunk>.<id>" (e.g. Speaker 2.1). The speaker
	identification step then maps every label to a real attendee.
	"""
	multi = len(chunk_results) > 1
	lines = []
	for idx, data in enumerate(chunk_results):
		offset = idx * chunk_seconds
		entries = sorted(
			(data.get("diarized_transcript") or {}).get("entries", []),
			key=lambda e: float(e.get("start_time_seconds", 0)),
		)
		if not entries and data.get("transcript"):
			entries = [
				{
					"speaker_id": "?",
					"transcript": data["transcript"],
					"start_time_seconds": 0,
					"end_time_seconds": 0,
				}
			]
		for e in entries:
			speaker = e.get("speaker_id", "?")
			label = f"{idx + 1}.{speaker}" if multi else f"{speaker}"
			start = int(float(e.get("start_time_seconds", 0))) + offset
			end = int(float(e.get("end_time_seconds", 0))) + offset
			lines.append(f"Speaker {label} [{_ts(start)}-{_ts(end)}]: {e.get('transcript', '')}")
	return "\n".join(lines)


def _ts(seconds):
	h, rem = divmod(seconds, 3600)
	m, s = divmod(rem, 60)
	return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
