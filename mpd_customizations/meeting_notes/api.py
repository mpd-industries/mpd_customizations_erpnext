"""API for the Projects board (/boards) and its one-screen meeting flow.

Flow: start_meeting -> upload_segment (every minute while recording) -> finish_meeting.
Everything after the last upload runs on the server, so the user's computer can
go away at any point. If it does so mid-recording, the scheduler notices that
segments stopped arriving and calls finish_recording itself.
"""

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from mpd_customizations.meeting_notes import audio

# "Overdue" is set by ERPNext's daily job on late tasks, so it is a real status
# that must be shown (and treated as open) everywhere.
OPEN_STATUSES = ["Overdue", "Open", "Working", "Pending Review"]
BOARD_COLUMNS = [*OPEN_STATUSES, "Completed"]
ACTIVE_STATUSES = ("Recording", "Transcribing", "Processing")
DONE_LIMIT = 30
TASK_FIELDS = [
	"name",
	"subject",
	"status",
	"priority",
	"exp_end_date",
	"_assign",
	"parent_task",
	"project",
	"modified",
]


def _check_project(project):
	if not frappe.has_permission("Project", "read", project):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def _meeting(name, ptype="read"):
	doc = frappe.get_doc("Meeting Note", name)
	if not doc.has_permission(ptype):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return doc


def _norm_task(t):
	"""Decode assignees; send the due date as YYYY-MM-DD (exp_end_date is a Datetime here)."""
	t["assigned_to"] = _assignees(t.pop("_assign", None))
	if t.get("exp_end_date"):
		t["exp_end_date"] = str(t["exp_end_date"])[:10]
	return t


def _assignees(raw):
	try:
		return json.loads(raw) if raw else []
	except ValueError:
		return []


# ─── projects + board ────────────────────────────────────────────────────────


def _assigned_filter(user):
	# _assign is a JSON list of user ids; quote the id so "a@x.com" does not match "aa@x.com".
	return ["_assign", "like", f'%"{user}"%']


def _load_tasks(filters, extra=None):
	"""Open tasks (all) plus recently completed ones, with assignees decoded."""
	base = list(filters) + (extra or [])
	tasks = frappe.get_list(
		"Task",
		filters=[*base, ["status", "in", OPEN_STATUSES]],
		fields=TASK_FIELDS,
		order_by="exp_end_date asc",
		limit=1000,
	)
	tasks += frappe.get_list(
		"Task",
		filters=[*base, ["status", "=", "Completed"]],
		fields=TASK_FIELDS,
		order_by="modified desc",
		limit=DONE_LIMIT,
	)
	for t in tasks:
		_norm_task(t)
	return tasks


def _user_names(users):
	users = [u for u in set(users) if u]
	if not users:
		return {}
	return {
		u.name: u.full_name or u.name
		for u in frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "full_name"])
	}


def _project_names(projects):
	projects = [p for p in set(projects) if p]
	if not projects:
		return {}
	return dict(
		frappe.get_all(
			"Project", filters={"name": ["in", projects]}, fields=["name", "project_name"], as_list=True
		)
	)


def _board_payload(tasks, **extra):
	users = [u for t in tasks for u in t["assigned_to"]]
	return {
		"columns": BOARD_COLUMNS,
		"tasks": tasks,
		"user_names": _user_names(users),
		"project_names": _project_names(t.project for t in tasks),
		"today": frappe.utils.nowdate(),
		**extra,
	}


@frappe.whitelist()
def list_projects(include_closed=0):
	filters = {} if int(include_closed) else {"status": "Open"}
	projects = frappe.get_list(
		"Project",
		filters=filters,
		fields=["name", "project_name", "status", "percent_complete", "expected_end_date", "modified"],
		order_by="modified desc",
		limit=500,
	)
	if not projects:
		return []
	names = [p.name for p in projects]
	counts = frappe.get_all(
		"Task",
		filters={"project": ["in", names], "status": ["in", OPEN_STATUSES]},
		fields=["project", "status", {"COUNT": "name", "as": "n"}],
		group_by="project, status",
	)
	open_by, overdue_by = {}, {}
	for c in counts:
		open_by[c.project] = open_by.get(c.project, 0) + c.n
		if c.status == "Overdue":
			overdue_by[c.project] = c.n
	live = {
		m.project: m.name
		for m in frappe.get_all(
			"Meeting Note",
			filters={"status": "Recording", "project": ["in", names]},
			fields=["name", "project"],
		)
	}
	for p in projects:
		p["open_tasks"] = open_by.get(p.name, 0)
		p["overdue_tasks"] = overdue_by.get(p.name, 0)
		p["live_meeting"] = live.get(p.name)
	return projects


@frappe.whitelist()
def get_board(project):
	_check_project(project)
	proj = frappe.db.get_value("Project", project, ["name", "project_name", "status"], as_dict=True)
	meetings = frappe.get_list(
		"Meeting Note",
		filters={"project": project},
		fields=["name", "title", "status", "meeting_date", "duration_seconds"],
		order_by="meeting_date desc",
		limit=20,
	)
	return _board_payload(
		_load_tasks([["project", "=", project]]),
		project=proj,
		meetings=meetings,
		can_record=frappe.has_permission("Meeting Note", "create"),
	)


@frappe.whitelist()
def get_person_tasks(user, project=None):
	"""Everything assigned to one person, across all projects (or one project)."""
	filters = [_assigned_filter(user)]
	if project:
		filters.append(["project", "=", project])
	person = frappe.db.get_value("User", user, ["name", "full_name"], as_dict=True)
	if not person:
		frappe.throw(_("User {0} not found").format(user))
	return _board_payload(_load_tasks(filters), person=person)


def _task_row(name):
	return _norm_task(frappe.get_list("Task", filters={"name": name}, fields=TASK_FIELDS, limit=1)[0])


@frappe.whitelist()
def set_task_status(task, status, due_date=None):
	if status not in BOARD_COLUMNS:
		frappe.throw(_("Unknown status {0}").format(status))
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if due_date:
		doc.exp_end_date = due_date
	doc.status = status
	if status == "Completed" and not doc.completed_on:
		doc.completed_on = frappe.utils.nowdate()
	doc.save()
	return _task_row(doc.name)


@frappe.whitelist()
def update_task(task, exp_end_date=None, priority=None, subject=None):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if exp_end_date is not None:
		doc.exp_end_date = exp_end_date or None
	if priority:
		doc.priority = priority
	if subject:
		doc.subject = subject
	# A late task given a new future date is no longer overdue.
	if doc.status == "Overdue" and doc.exp_end_date and str(doc.exp_end_date) >= frappe.utils.nowdate():
		doc.status = "Open"
	doc.save()
	return _task_row(doc.name)


@frappe.whitelist()
def set_task_assignees(task, users):
	"""Make the task's assignees exactly `users` (adds and removes ToDo assignments)."""
	from frappe.desk.form import assign_to

	if isinstance(users, str):
		users = json.loads(users)
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	current = _assignees(doc.get("_assign"))
	to_add = [u for u in users if u not in current]
	for u in current:
		if u not in users:
			assign_to.remove("Task", task, u)
	if to_add:
		assign_to.add({"assign_to": to_add, "doctype": "Task", "name": task, "notify": 1})
	return _task_row(task)


@frappe.whitelist()
def create_task(project, subject, assignees=None, exp_end_date=None, priority="Medium", status="Open"):
	_check_project(project)
	if isinstance(assignees, str):
		assignees = json.loads(assignees) if assignees.startswith("[") else [assignees]
	doc = frappe.get_doc(
		{
			"doctype": "Task",
			"project": project,
			"subject": subject.strip(),
			"priority": priority,
			"status": status if status in OPEN_STATUSES[1:] else "Open",
			"exp_end_date": exp_end_date or None,
		}
	).insert()
	if assignees:
		from frappe.desk.form import assign_to

		assign_to.add({"assign_to": assignees, "doctype": "Task", "name": doc.name, "notify": 1})
	return _task_row(doc.name)


ACTIVITY_TYPES = ("Comment", "Assigned", "Assignment Completed", "Attachment", "Info", "Edit")


@frappe.whitelist()
def get_task_detail(task):
	"""Everything the task drawer shows: context, subtasks, files, comments, activity."""
	doc = frappe.get_doc("Task", task)
	doc.check_permission("read")

	comments = frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": "Task",
			"reference_name": task,
			"comment_type": ["in", ACTIVITY_TYPES],
		},
		fields=["name", "comment_type", "content", "comment_email", "owner", "creation"],
		order_by="creation asc",
		limit=500,
	)
	subtasks = frappe.get_list(
		"Task",
		filters={"parent_task": task},
		fields=["name", "subject", "status", "exp_end_date", "_assign"],
		order_by="creation asc",
	)
	for t in subtasks:
		_norm_task(t)
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "Task", "attached_to_name": task},
		fields=["name", "file_name", "file_url", "creation"],
		order_by="creation desc",
	)
	meetings = frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": "Task",
			"reference_name": task,
			"comment_type": "Comment",
			"content": ["like", "[Meeting Update%"],
		},
		pluck="name",
	)

	row = _task_row(task)
	people = set(row["assigned_to"]) | {c.owner for c in comments} | {doc.owner}
	people |= {u for t in subtasks for u in t["assigned_to"]}
	if doc.get("suggested_assignee"):
		people.add(doc.suggested_assignee)
	return {
		**row,
		"md_description": doc.get("md_description") or "",
		# Older tasks only have the HTML description (now hidden on the form).
		"html_description": "" if doc.get("md_description") else (doc.description or ""),
		"parent_task": doc.parent_task,
		"parent_subject": frappe.db.get_value("Task", doc.parent_task, "subject")
		if doc.parent_task
		else None,
		"project_name": frappe.db.get_value("Project", doc.project, "project_name") if doc.project else None,
		"owner": doc.owner,
		"creation": doc.creation,
		"completed_on": doc.get("completed_on"),
		"suggested_assignee": doc.get("suggested_assignee"),
		"subtasks": subtasks,
		"files": files,
		"comments": comments,
		"meeting_updates": len(meetings),
		"user_names": _user_names(people),
		"can_write": doc.has_permission("write"),
	}


@frappe.whitelist()
def add_task_comment(task, content):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("read")
	content = (content or "").strip()
	if not content:
		frappe.throw(_("Comment is empty."))
	# Same call the desk comment box uses, so mentions and notifications behave the same.
	doc.add_comment("Comment", frappe.utils.escape_html(content).replace("\n", "<br>"))
	return get_task_detail(task)


@frappe.whitelist()
def set_task_description(task, md_description):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	doc.md_description = md_description or ""
	doc.save()
	return get_task_detail(task)


@frappe.whitelist()
def search_users(txt=""):
	return frappe.get_all(
		"User",
		filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]},
		or_filters={"full_name": ["like", f"%{txt}%"], "name": ["like", f"%{txt}%"]},
		fields=["name", "full_name"],
		limit=10,
	)


# ─── meetings ────────────────────────────────────────────────────────────────


def _default_attendees(project):
	"""Assignees of open tasks, plus whoever attended this project's last meeting."""
	users = []
	for t in frappe.get_all(
		"Task", filters={"project": project, "status": ["in", OPEN_STATUSES]}, fields=["_assign"]
	):
		for u in _assignees(t._assign):
			if u not in users:
				users.append(u)
	last = frappe.get_all(
		"Meeting Note", filters={"project": project}, order_by="meeting_date desc", limit=1, pluck="name"
	)
	if last:
		for u in frappe.get_all(
			"Meeting Note Attendee", filters={"parent": last[0], "parenttype": "Meeting Note"}, pluck="user"
		):
			if u and u not in users:
				users.append(u)
	if frappe.session.user not in users:
		users.insert(0, frappe.session.user)
	return frappe.get_all(
		"User", filters={"name": ["in", users], "enabled": 1}, fields=["name", "full_name", "email"]
	)


@frappe.whitelist()
def start_meeting(project, title=None):
	_check_project(project)
	running = frappe.get_all(
		"Meeting Note",
		filters={"project": project, "status": "Recording", "owner": frappe.session.user},
		pluck="name",
		limit=1,
	)
	if running:
		return get_meeting(running[0])

	project_name = frappe.db.get_value("Project", project, "project_name") or project
	stamp = frappe.utils.format_datetime(now_datetime(), "dd MMM yyyy, hh:mm a")
	doc = frappe.get_doc(
		{
			"doctype": "Meeting Note",
			"title": title or f"{project_name} — {stamp}",
			"project": project,
			"meeting_date": now_datetime(),
			"status": "Recording",
			"recording_started_at": now_datetime(),
			"attendees": [
				{"user": u.name, "full_name": u.full_name, "email": u.email}
				for u in _default_attendees(project)
			],
		}
	)
	doc.insert()
	frappe.db.commit()
	return get_meeting(doc.name)


@frappe.whitelist()
def get_meeting(name):
	doc = _meeting(name)
	actions = []
	if doc.task_actions:
		try:
			actions = json.loads(doc.task_actions)
		except ValueError:
			actions = []
	if actions:
		info = {
			t.name: t
			for t in frappe.get_all(
				"Task",
				filters={"name": ["in", [a["task"] for a in actions if a.get("task")]]},
				fields=["name", "subject", "status"],
			)
		}
		for a in actions:
			t = info.get(a.get("task"))
			a["subject"] = t.subject if t else ""
			a["task_status"] = t.status if t else ""

	segments = audio.list_segments(doc.name) if doc.status == "Recording" else []
	error = doc.extraction_log if doc.status == "Failed" else None
	return {
		"name": doc.name,
		"title": doc.title,
		"project": doc.project,
		"status": doc.status,
		"meeting_date": doc.meeting_date,
		"recording_started_at": doc.recording_started_at,
		"duration_seconds": doc.duration_seconds,
		"segments_received": len(segments),
		# Continue numbering after the last stored segment when a reloaded tab resumes.
		"next_seq": (int(segments[-1].file_name.rsplit("-", 1)[-1].split(".")[0]) + 1) if segments else 0,
		"attendees": [{"user": a.user, "full_name": a.full_name or a.user} for a in doc.attendees if a.user],
		"summary": doc.meeting_summary,
		"transcript": doc.transcript,
		"has_audio": bool(doc.audio_file),
		"actions": actions,
		"progress": None if doc.status == "Failed" else (doc.extraction_log or "")[:200],
		"error": (error or "").split("\n\n")[0] if error else None,
		"can_write": doc.has_permission("write"),
	}


@frappe.whitelist()
def set_attendees(name, users):
	doc = _meeting(name, "write")
	if isinstance(users, str):
		users = json.loads(users)
	info = {
		u.name: u
		for u in frappe.get_all(
			"User", filters={"name": ["in", users]}, fields=["name", "full_name", "email"]
		)
	}
	doc.set("attendees", [])
	for u in users:
		if u in info:
			doc.append("attendees", {"user": u, "full_name": info[u].full_name, "email": info[u].email})
	doc.save()
	return get_meeting(name)


@frappe.whitelist()
def upload_segment(name, seq):
	"""Store one recorded segment (multipart field "file"). Idempotent per seq."""
	doc = _meeting(name, "write")
	if doc.status != "Recording":
		# The server already finished this meeting (e.g. the browser was offline
		# for too long). Tell the client to stop rather than silently drop audio.
		return {"accepted": False, "status": doc.status}

	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("No audio in request."))
	content = upload.stream.read()
	if not content:
		return {"accepted": True, "empty": True}
	ext = (upload.filename or "").rsplit(".", 1)[-1].lower() if "." in (upload.filename or "") else "webm"
	if ext not in ("webm", "ogg", "mp4", "m4a", "mp3", "wav", "aac", "flac", "opus"):
		ext = "webm"
	audio.save_segment(doc.name, int(seq), content, ext)
	frappe.db.set_value("Meeting Note", doc.name, "last_heartbeat", now_datetime(), update_modified=False)
	return {"accepted": True, "status": "Recording"}


@frappe.whitelist()
def heartbeat(name):
	doc = _meeting(name, "write")
	if doc.status == "Recording":
		frappe.db.set_value("Meeting Note", doc.name, "last_heartbeat", now_datetime(), update_modified=False)
	return {"status": doc.status}


@frappe.whitelist()
def finish_meeting(name):
	_meeting(name, "write")
	finish_recording(name)
	return get_meeting(name)


def finish_recording(name, reason=None):
	"""Move a Recording meeting into the server-side pipeline. Safe to call twice."""
	frappe.db.sql(
		"""update `tabMeeting Note` set status='Transcribing', extraction_log=%s, modified=%s
		where name=%s and status='Recording'""",
		(reason or "Recording finished. Queued for transcription…", now_datetime(), name),
	)
	frappe.db.commit()
	if frappe.db.get_value("Meeting Note", name, "status") != "Transcribing":
		return
	_enqueue(name)


def _enqueue(name):
	frappe.enqueue(
		"mpd_customizations.meeting_notes.action_extraction.pipeline.run_meeting",
		meeting_note_name=name,
		queue="long",
		timeout=4 * 3600,
		job_id=f"meeting_note::{name}",
		deduplicate=True,
	)
	frappe.publish_realtime("meeting_note_update", {"name": name, "status": "Transcribing"})


@frappe.whitelist()
def retry_meeting(name, retranscribe=0):
	"""Re-run the whole server pipeline for a meeting (e.g. after a failure)."""
	doc = _meeting(name, "write")
	if doc.status in ACTIVE_STATUSES:
		frappe.throw(_("This meeting is still {0}.").format(doc.status))
	if not (doc.audio_file or doc.transcript or audio.list_segments(doc.name)):
		frappe.throw(_("There is no audio or transcript to process."))
	values = {"status": "Transcribing", "extraction_log": "Retry queued…"}
	if int(retranscribe) and (doc.audio_file or audio.list_segments(doc.name)):
		values["transcript"] = None
	frappe.db.set_value("Meeting Note", name, values)
	frappe.db.commit()
	_enqueue(name)
	return get_meeting(name)


@frappe.whitelist()
def discard_task(name, task):
	"""Undo a task the AI created for this meeting by cancelling it."""
	doc = _meeting(name, "write")
	created = {a.get("task") for a in json.loads(doc.task_actions or "[]") if a.get("action") == "created"}
	if task not in created:
		frappe.throw(_("Only tasks created by this meeting can be discarded here."))
	t = frappe.get_doc("Task", task)
	t.check_permission("write")
	t.status = "Cancelled"
	t.save()
	return get_meeting(name)
