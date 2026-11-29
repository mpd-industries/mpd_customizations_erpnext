import json
import os

import frappe
from frappe import _

from mpd_customizations.meeting_notes.action_extraction import tools as _tools
from mpd_customizations.meeting_notes.action_extraction.prompt import (
	build_new_tasks_prompt,
	build_speaker_id_prompt,
	build_task_batch_prompt,
	resolve_attendees,
)
from mpd_customizations.meeting_notes.action_extraction.tool_definitions import (
	NEW_TASK_TOOLS,
	REOPEN_TOOLS,
	TASK_UPDATE_TOOLS,
)

BATCH_SIZE = 5

# ─── public entry points ──────────────────────────────────────────────────────


def run_meeting(meeting_note_name):
	"""Full server-side chain: audio -> transcript -> task updates -> Completed.

	Runs as one background job so nothing depends on the user's browser staying open.
	"""
	doc = frappe.get_doc("Meeting Note", meeting_note_name)
	try:
		if not doc.transcript:
			_set_status(meeting_note_name, "Transcribing", "Building audio and transcribing…")
			from mpd_customizations.meeting_notes import audio

			transcript = audio.transcribe(doc)
			frappe.db.set_value("Meeting Note", meeting_note_name, "transcript", transcript)
			frappe.db.commit()
	except Exception:
		_fail(meeting_note_name, "Transcription")
		return

	_set_status(meeting_note_name, "Processing", "Transcript ready. Updating tasks…")
	run(meeting_note_name, auto_apply=True)


def run_transcription(meeting_note_name):
	"""Transcribe only (kept for the MCP tools and older callers)."""
	doc = frappe.get_doc("Meeting Note", meeting_note_name)
	try:
		from mpd_customizations.meeting_notes import audio

		transcript = audio.transcribe(doc)
		frappe.db.set_value(
			"Meeting Note",
			meeting_note_name,
			{"transcript": transcript, "status": "Draft", "extraction_log": "Transcription completed."},
		)
		frappe.db.commit()
	except Exception:
		_fail(meeting_note_name, "Transcription")


def _set_status(name, status, log=None):
	values = {"status": status}
	if log is not None:
		values["extraction_log"] = log
	frappe.db.set_value("Meeting Note", name, values)
	frappe.db.commit()
	frappe.publish_realtime("meeting_note_update", {"name": name, "status": status}, after_commit=False)


def _fail(name, stage):
	tb = frappe.get_traceback()
	frappe.db.rollback()
	_set_status(name, "Failed", f"{stage} failed.\n\n{tb}")
	frappe.log_error(tb, f"Meeting Note {stage} Failed: {name}")


def run(meeting_note_name, auto_apply=False):
	"""
	Pipeline:
	  1. Identify speakers
	  2. Process open tasks in batches of 5
	  3. Extract new tasks + reopen recently-closed ones
	  4. Generate meeting summary
	"""
	doc = frappe.get_doc("Meeting Note", meeting_note_name)
	log_entries = []
	actions = []

	try:
		import litellm

		model, api_key, api_base, extra_headers = _resolve_llm_credentials()

		if not doc.transcript:
			frappe.throw("No transcript found. Run transcription first.")

		attendees = resolve_attendees(doc)
		kwargs = _build_kwargs(model, api_key, api_base, extra_headers)

		# ── Step 1: Identify speakers ────────────────────────────────────────
		speaker_map = _identify_speakers(doc, attendees, litellm, kwargs)
		speaker_map_text = _format_speaker_map(speaker_map, attendees)
		log_entries.append({"step": "speaker_identification", "result": speaker_map})

		frappe.db.set_value(
			"Meeting Note", doc.name, "extraction_log", json.dumps({"speaker_map": speaker_map}, indent=2)
		)
		frappe.db.commit()

		# ── Step 2: Fetch all tasks ───────────────────────────────────────────
		backlog = _tools.get_backlog(doc.project)
		open_tasks = backlog["tasks"]
		recent_closed = backlog.get("recently_closed", [])

		log_entries.append(
			{
				"step": "backlog_fetched",
				"open_count": len(open_tasks),
				"closed_count": len(recent_closed),
			}
		)

		# ── Step 3: Process tasks in batches of BATCH_SIZE ───────────────────
		for i in range(0, len(open_tasks), BATCH_SIZE):
			batch = open_tasks[i : i + BATCH_SIZE]
			results = _process_task_batch(batch, doc, attendees, speaker_map_text, litellm, kwargs, actions)
			log_entries.append(
				{
					"step": "task_batch",
					"batch": i // BATCH_SIZE + 1,
					"tasks": [t["name"] for t in batch],
					"result": results,
				}
			)

		# ── Step 4: New tasks + reopen recently-closed ────────────────────────
		result = _extract_and_reopen(
			open_tasks, recent_closed, doc, attendees, speaker_map_text, litellm, kwargs, actions
		)
		log_entries.append({"step": "new_tasks_and_reopen", "result": result})

		# ── Step 5: Generate meeting summary ─────────────────────────────────
		summary = _generate_summary(doc, attendees, speaker_map_text, litellm, kwargs)
		log_entries.append({"step": "summary_generated", "length": len(summary)})

		# ── Done ──────────────────────────────────────────────────────────────
		doc.reload()
		doc.extraction_log = json.dumps(log_entries, indent=2, ensure_ascii=False)
		doc.meeting_summary = summary
		doc.task_actions = json.dumps(actions, ensure_ascii=False)
		# Task updates are applied as the AI makes them (new tasks are created and
		# assigned immediately), so the server-driven flow finishes as Completed.
		doc.status = "Completed" if auto_apply else "Review"
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		frappe.publish_realtime("meeting_note_update", {"name": doc.name, "status": doc.status})

	except Exception:
		if actions:
			frappe.db.set_value("Meeting Note", meeting_note_name, "task_actions", json.dumps(actions))
			frappe.db.commit()
		_fail(meeting_note_name, "Extraction")


RECORDING_IDLE_MINUTES = 10
STUCK_JOB_MINUTES = 180


def reset_stuck_jobs():
	"""Scheduler (every 15 min): finish abandoned recordings, fail jobs that died."""
	import frappe.utils

	now = frappe.utils.now_datetime()

	# A recording whose browser stopped sending audio (laptop closed, crash, power cut)
	# is finished on the server with whatever audio already arrived.
	idle_cutoff = frappe.utils.add_to_date(now, minutes=-RECORDING_IDLE_MINUTES)
	for row in frappe.get_all(
		"Meeting Note",
		filters={"status": "Recording", "last_heartbeat": ["<", idle_cutoff]},
		pluck="name",
	):
		from mpd_customizations.meeting_notes.api import finish_recording

		try:
			finish_recording(row, reason="Browser stopped sending audio; finished by the server.")
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"Could not auto-finish Meeting Note {row}")

	# Recordings that never sent a single segment.
	for row in frappe.get_all(
		"Meeting Note",
		filters={"status": "Recording", "last_heartbeat": ["is", "not set"], "modified": ["<", idle_cutoff]},
		pluck="name",
	):
		_set_status(row, "Failed", "No audio was received from the browser.")

	stuck_cutoff = frappe.utils.add_to_date(now, minutes=-STUCK_JOB_MINUTES)
	for row in frappe.get_all(
		"Meeting Note",
		filters={"status": ["in", ["Processing", "Transcribing"]], "modified": ["<", stuck_cutoff]},
		pluck="name",
	):
		_set_status(
			row, "Failed", f"Background job did not finish within {STUCK_JOB_MINUTES} minutes. Use Retry."
		)
		frappe.log_error(
			f"Meeting Note {row} was stuck and has been marked Failed.", "Meeting Note Stuck Job"
		)


# ─── pipeline steps ───────────────────────────────────────────────────────────


def _identify_speakers(doc, attendees, litellm, kwargs):
	system_prompt = build_speaker_id_prompt(attendees)
	transcript_sample = _speaker_sample(doc.transcript)

	try:
		response = litellm.completion(
			messages=[
				{"role": "system", "content": system_prompt},
				{"role": "user", "content": f"Transcript (first portion):\n{transcript_sample}"},
			],
			model=kwargs["model"],
			api_key=kwargs["api_key"],
			api_base=kwargs["api_base"],
			**({"extra_headers": kwargs["extra_headers"]} if kwargs.get("extra_headers") else {}),
			max_tokens=1000,
		)
		raw = response.choices[0].message.content or "{}"
		raw = raw.strip().strip("```json").strip("```").strip()
		return json.loads(raw)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Speaker identification failed — continuing without it")
		return {}


def _speaker_sample(transcript, per_speaker=6, head_chars=3000, max_chars=9000):
	"""Opening of the meeting plus a few lines from every speaker label.

	Long meetings have per-chunk labels, so the first few thousand characters
	would miss most of them.
	"""
	import re

	sample = [transcript[:head_chars]]
	seen = {}
	for line in transcript.splitlines():
		m = re.match(r"(Speaker [^\s\[]+)", line)
		if not m:
			continue
		label = m.group(1)
		if seen.get(label, 0) < per_speaker:
			seen[label] = seen.get(label, 0) + 1
			sample.append(line)
	return "\n".join(sample)[:max_chars]


def _process_task_batch(tasks, doc, attendees, speaker_map_text, litellm, kwargs, actions=None):
	"""
	One LLM call for up to BATCH_SIZE tasks.
	LLM calls update_existing_task for each task it finds discussed; skips the rest.
	"""
	system_prompt = build_task_batch_prompt(
		tasks=tasks,
		attendees=attendees,
		speaker_map_text=speaker_map_text,
		meeting_date=str(doc.meeting_date),
	)

	task_details = "\n\n".join(_format_task_for_prompt(t) for t in tasks)
	user_message = f"{task_details}\n\n--- FULL TRANSCRIPT ---\n{doc.transcript}\n--- END ---"

	messages = [
		{"role": "system", "content": system_prompt},
		{"role": "user", "content": user_message},
	]

	# Allow up to 4 rounds per task in the batch
	return _run_tool_loop(
		messages, TASK_UPDATE_TOOLS, litellm, kwargs, max_rounds=len(tasks) * 4, actions=actions
	)


def _generate_summary(doc, attendees, speaker_map_text, litellm, kwargs):
	attendee_names = ", ".join(a["full_name"] for a in attendees if a.get("full_name")) or "unknown attendees"
	system = (
		"You summarize meeting transcripts. Write a concise 3-6 sentence paragraph covering: "
		"who attended, what was discussed, key decisions made, and any open questions. "
		"Do not list tasks — just summarize the conversation. Plain text, no markdown."
	)
	user = (
		f"Meeting: {doc.title}\nDate: {doc.meeting_date}\nAttendees: {attendee_names}\n"
		f"Speaker map:\n{speaker_map_text}\n\n"
		f"--- TRANSCRIPT ---\n{doc.transcript}\n--- END ---"
	)
	try:
		response = litellm.completion(
			messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
			model=kwargs["model"],
			api_key=kwargs["api_key"],
			api_base=kwargs["api_base"],
			**({"extra_headers": kwargs["extra_headers"]} if kwargs.get("extra_headers") else {}),
			max_tokens=400,
		)
		return (response.choices[0].message.content or "").strip()
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Meeting summary generation failed")
		return ""


def _extract_and_reopen(
	open_tasks, recent_closed, doc, attendees, speaker_map_text, litellm, kwargs, actions=None
):
	system_prompt = build_new_tasks_prompt(
		attendees=attendees,
		speaker_map_text=speaker_map_text,
		meeting_date=str(doc.meeting_date),
	)

	all_tasks = open_tasks + recent_closed
	task_list = (
		"\n".join(f"  - {t['name']}: {t['subject']} [status: {t['status']}]" for t in all_tasks)
		or "  (no existing tasks)"
	)

	user_message = (
		f"Meeting Title: {doc.title}\n"
		f"Project: {doc.project}\n"
		f"Date: {doc.meeting_date}\n\n"
		f"Existing tasks (do NOT recreate these):\n{task_list}\n\n"
		f"Recently closed tasks that could be reopened:\n"
		+ ("\n".join(f"  - {t['name']}: {t['subject']}" for t in recent_closed) or "  (none)")
		+ f"\n\n--- FULL TRANSCRIPT ---\n{doc.transcript}\n--- END ---"
	)

	messages = [
		{"role": "system", "content": system_prompt},
		{"role": "user", "content": user_message},
	]

	all_tools = NEW_TASK_TOOLS + REOPEN_TOOLS
	return _run_tool_loop(messages, all_tools, litellm, kwargs, max_rounds=15, actions=actions)


# ─── tool execution ───────────────────────────────────────────────────────────


def _run_tool_loop(messages, tools, litellm, kwargs, max_rounds=5, actions=None):
	call_kwargs = dict(
		model=kwargs["model"],
		api_key=kwargs["api_key"],
		api_base=kwargs["api_base"],
		tools=tools,
		tool_choice="auto",
	)
	if kwargs.get("extra_headers"):
		call_kwargs["extra_headers"] = kwargs["extra_headers"]

	msg = None
	for _round in range(max_rounds):
		response = litellm.completion(messages=messages, **call_kwargs)
		msg = response.choices[0].message
		messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": msg.tool_calls})

		if not msg.tool_calls:
			break

		for tc in msg.tool_calls:
			fn_name = tc.function.name
			try:
				fn_args = json.loads(tc.function.arguments)
			except json.JSONDecodeError:
				fn_args = {}

			result = _dispatch_tool(fn_name, fn_args)
			if actions is not None and isinstance(result, dict) and not result.get("error"):
				actions.append(_describe_action(fn_name, fn_args, result))

			messages.append(
				{
					"role": "tool",
					"tool_call_id": tc.id,
					"content": json.dumps(result),
				}
			)

	return (msg.content or "") if msg else ""


def _dispatch_tool(name, args):
	dispatch = {
		"update_existing_task": _tools.update_existing_task,
		"reopen_task": _tools.reopen_task,
		"create_pending_task": _tools.create_pending_task,
		"create_subtask": _tools.create_subtask,
	}
	fn = dispatch.get(name)
	if not fn:
		return {"error": f"Unknown tool: {name}"}
	try:
		return fn(**args)
	except Exception as exc:
		frappe.log_error(frappe.get_traceback(), f"Tool call failed: {name}")
		return {"error": str(exc), "tool": name}


def _describe_action(name, args, result):
	task = result.get("name") or result.get("task") or args.get("task_name")
	kind = {
		"update_existing_task": "updated",
		"reopen_task": "reopened",
		"create_pending_task": "created",
		"create_subtask": "created",
	}.get(name, name)
	note = args.get("comment") or args.get("subject") or ""
	return {"task": task, "action": kind, "note": note[:300]}


# ─── formatting helpers ───────────────────────────────────────────────────────


def _format_task_for_prompt(task):
	return (
		f"Task: {task['name']}\n"
		f"Subject: {task['subject']}\n"
		f"Status: {task.get('status', 'Open')}\n"
		f"Assigned to: {task.get('assigned_to') or 'Unassigned'}\n"
		f"Due date: {task.get('exp_end_date') or 'Not set'}\n"
		f"Priority: {task.get('priority', 'Medium')}\n"
		f"Description:\n{task.get('description') or '(none)'}"
	)


def _format_speaker_map(speaker_map, attendees):
	if not speaker_map:
		return "(speaker identification was not possible)"

	user_to_name = {a["user_id"]: a["full_name"] for a in attendees if a["user_id"]}
	lines = []
	for label, user_id in sorted(speaker_map.items()):
		if user_id:
			name = user_to_name.get(user_id, user_id)
			lines.append(f"  {label} → {name} ({user_id})")
		else:
			lines.append(f"  {label} → Unknown")
	return "\n".join(lines) if lines else "(no speakers identified)"


# ─── LLM credentials ─────────────────────────────────────────────────────────


def _build_kwargs(model, api_key, api_base, extra_headers):
	return {
		"model": model,
		"api_key": api_key,
		"api_base": api_base,
		"extra_headers": extra_headers or {},
	}


def _resolve_llm_credentials():
	results = frappe.get_all(
		"AI Task Config",
		filters={"task_key": "meeting_note_extraction", "is_active": 1},
		fields=["name"],
		limit=1,
	)
	if results:
		config = frappe.get_doc("AI Task Config", results[0].name)
		provider = frappe.get_doc("LLM Provider", config.llm_provider)
		api_key = provider.get_password("api_key")
		api_base = provider.api_base
		model = config.model
		return model, api_key, api_base, _openrouter_headers(api_base, model)

	api_key = os.environ.get("OPENROUTER_API_KEY") or frappe.conf.get("openrouter_api_key")
	model = (
		os.environ.get("OPENROUTER_MODEL")
		or frappe.conf.get("openrouter_model")
		or "openrouter/anthropic/claude-sonnet-4-6"
	)
	if not api_key:
		frappe.throw(
			_(
				"Meeting note extraction is not configured. "
				"Options: (1) AI Task Config with task_key='meeting_note_extraction' in ERPNext UI, "
				"(2) env var OPENROUTER_API_KEY, "
				"(3) bench set-config openrouter_api_key YOUR_KEY"
			)
		)
	api_base = "https://openrouter.ai/api/v1"
	return model, api_key, api_base, _openrouter_headers(api_base, model)


def _validate_sarvam_key():
	key = os.environ.get("SARVAM_API_KEY") or frappe.conf.get("sarvam_api_key")
	if not key:
		frappe.throw(
			_(
				"Sarvam API key not configured. "
				"Set env var SARVAM_API_KEY or run: bench set-config sarvam_api_key YOUR_KEY"
			)
		)


def _openrouter_headers(api_base, model):
	base = (api_base or "").lower()
	m = (model or "").lower()
	if "openrouter.ai" in base or m.startswith("openrouter/"):
		site = frappe.utils.get_url() or "https://localhost"
		return {
			"HTTP-Referer": site,
			"X-Title": "MPD Meeting Notes - Action Extraction",
		}
	return {}
