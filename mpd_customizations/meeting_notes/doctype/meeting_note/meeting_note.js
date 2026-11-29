// ─────────────────────────────────────────────────────────────────────────────
// Meeting Note — desk form
//
// Recording and processing happen on the project board (/boards), which is a
// single screen: record → server transcribes (55-minute chunks) → tasks are
// updated automatically. This form is for looking at a meeting's data; the
// review dialog below is only for older meetings left in "Review".
// ─────────────────────────────────────────────────────────────────────────────

frappe.ui.form.on("Meeting Note", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.project) {
            frm.add_custom_button(__("Open Meeting"), () => {
                window.location.href =
                    `/boards/p/${encodeURIComponent(frm.doc.project)}?meeting=${encodeURIComponent(frm.doc.name)}`;
            }).addClass("btn-primary");
        }

        if (frm.doc.status === "Review") {
            frm.add_custom_button(__("Review Actions"), () => _openReviewDialog(frm));
        }

        if (["Recording", "Transcribing", "Processing"].includes(frm.doc.status)) {
            frm.dashboard.set_headline(
                __("This meeting is {0}. It finishes on the server; the page shows the result when done.", [frm.doc.status.toLowerCase()])
            );
        }

        if (frm.doc.project) _loadTaskTable(frm);
    },

    project(frm) {
        if (frm.doc.project) {
            _loadTaskTable(frm);
        } else {
            frm.get_field("project_tasks_html").$wrapper.html("");
        }
    },
});


// ─────────────────────────────────────────────────────────────────────────────
// REVIEW DIALOG (legacy meetings in "Review" status)
// ─────────────────────────────────────────────────────────────────────────────

async function _openReviewDialog(frm) {
    let tasks;
    try {
        const r = await frm.call("get_pending_tasks");
        tasks = r.message || [];
    } catch (e) {
        frappe.msgprint({ title: __("Error"), message: e.message, indicator: "red" });
        return;
    }

    if (!tasks.length) {
        frappe.msgprint({ title: __("No Pending Actions"), message: __("No new tasks are pending review. Existing task updates were applied directly."), indicator: "blue" });
        return;
    }

    // Choice dialog: approve all vs review each
    const taskListHtml = tasks.map((t) =>
        `<tr>
            <td style="font-family:monospace;font-size:11px">
                <a href="/app/task/${t.name}" target="_blank">${t.name}</a>
            </td>
            <td>${frappe.utils.escape_html(t.subject)}</td>
            <td>${t.priority || "Medium"}</td>
            <td>${t.suggested_assignee || "<span class='text-muted'>Unassigned</span>"}</td>
        </tr>`
    ).join("");

    const choiceDialog = new frappe.ui.Dialog({
        title: __("{0} New Task(s) Pending Review", [tasks.length]),
        fields: [
            {
                fieldtype: "HTML",
                options: `
                    <p class="text-muted small">The AI created these new tasks. Existing task updates (comments, due dates, objectives) were applied directly.</p>
                    <table class="table table-bordered table-condensed" style="font-size:12px">
                        <thead style="background:#f7f7f7">
                            <tr><th>Task</th><th>Subject</th><th>Priority</th><th>Assignee</th></tr>
                        </thead>
                        <tbody>${taskListHtml}</tbody>
                    </table>`,
            },
        ],
        primary_action_label: __("Approve All"),
        primary_action: async () => {
            choiceDialog.hide();
            await _submitReview(frm, tasks, null);
        },
        secondary_action_label: __("Review Each"),
        secondary_action: () => {
            choiceDialog.hide();
            _openDetailedReview(frm, tasks);
        },
    });

    choiceDialog.show();
}

function _openDetailedReview(frm, tasks) {
    const fields = [];
    tasks.forEach((task, idx) => {
        if (idx > 0) fields.push({ fieldtype: "Section Break" });
        fields.push(
            {
                fieldtype: "HTML",
                options: `<div class="text-muted small mb-2">
                    Task ${idx + 1}
                    <a href="/app/task/${task.name}" target="_blank" style="font-family:monospace;font-size:11px;margin-left:6px">${task.name}</a>
                    ${task.parent_task ? `<span class="badge badge-secondary ml-1">subtask of ${task.parent_task}</span>` : ""}
                </div>`,
            },
            {
                label: __("Subject"),
                fieldname: `subject_${task.name}`,
                fieldtype: "Data",
                default: task.subject,
                reqd: 1,
            },
            { fieldtype: "Column Break" },
            {
                label: __("Priority"),
                fieldname: `priority_${task.name}`,
                fieldtype: "Select",
                options: "Urgent\nHigh\nMedium\nLow",
                default: task.priority || "Medium",
            },
            {
                label: __("Assignee"),
                fieldname: `assignee_${task.name}`,
                fieldtype: "Link",
                options: "User",
                default: task.suggested_assignee || "",
            },
            {
                label: __("Approve"),
                fieldname: `approve_${task.name}`,
                fieldtype: "Check",
                default: 1,
            },
            { fieldtype: "Section Break" },
            {
                label: __("Description"),
                fieldname: `desc_${task.name}`,
                fieldtype: "Small Text",
                default: task.description || "",
                read_only: 1,
            }
        );
    });

    const dialog = new frappe.ui.Dialog({
        title: __("Review Each Task"),
        size: "large",
        fields,
        primary_action_label: __("Confirm"),
        primary_action: async (values) => {
            dialog.hide();
            await _submitReview(frm, tasks, values);
        },
    });

    dialog.show();
}

async function _submitReview(frm, tasks, values) {
    // values is null when "Approve All" is chosen
    const allActions = tasks.map(task => ({
        task_name: task.name,
        assignee: values ? (values[`assignee_${task.name}`] || null) : null,
        action: values ? (values[`approve_${task.name}`] ? "approve" : "reject") : "approve",
    }));

    try {
        const r = await frm.call("bulk_approve", { approvals: allActions });
        const result = r.message || {};
        if (result.errors && result.errors.length) {
            frappe.msgprint({
                title: __("Some tasks failed"),
                message: result.errors.map(e => `${e.task}: ${e.error}`).join("<br>"),
                indicator: "red",
            });
        } else {
            frappe.show_alert({
                message: __("{0} approved, {1} rejected.", [result.approved || 0, result.rejected || 0]),
                indicator: "green",
            });
        }
        frm.reload_doc();
    } catch (e) {
        frappe.msgprint({ title: __("Error"), message: e.message, indicator: "red" });
    }
}


// ─────────────────────────────────────────────────────────────────────────────
// HELPERS
// ─────────────────────────────────────────────────────────────────────────────

async function _loadTaskTable(frm) {
    const wrapper = frm.get_field("project_tasks_html").$wrapper;
    wrapper.html(`<p class="text-muted small">Loading tasks…</p>`);

    let tasks = [];
    try {
        const r = await frm.call("get_project_tasks");
        tasks = r.message || [];
    } catch (e) {
        wrapper.html(`<p class="text-muted small">Could not load tasks.</p>`);
        return;
    }

    const now = new Date();
    const statusColour = { Open: "#3498db", Working: "#e67e22", "Pending Review": "#9b59b6", Completed: "#27ae60", Cancelled: "#95a5a6" };
    const priorityColour = { Urgent: "#e74c3c", High: "#e67e22", Medium: "#3498db", Low: "#95a5a6" };

    const rows = tasks.length ? tasks.map(t => {
        const due = t.exp_end_date
            ? `<span style="color:${new Date(t.exp_end_date) < now ? "#e74c3c" : "inherit"}">${t.exp_end_date}</span>`
            : `<span class="text-muted">—</span>`;
        const assignee = t.assigned_to
            ? `<span title="${t.assigned_to}">${t.assigned_to.split("@")[0]}</span>`
            : `<span class="text-muted">—</span>`;
        const dot = `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${priorityColour[t.priority] || "#ccc"};margin-right:4px;vertical-align:middle"></span>`;
        const statusBg = statusColour[t.status] || "#ccc";
        return `<tr>
            <td><a href="/app/task/${t.name}" target="_blank" style="font-family:monospace;font-size:11px">${t.name}</a></td>
            <td><a href="/app/task/${t.name}" target="_blank">${frappe.utils.escape_html(t.subject)}</a></td>
            <td>${dot}${t.priority || "—"}</td>
            <td>${assignee}</td>
            <td>${due}</td>
            <td><span style="display:inline-block;padding:2px 7px;border-radius:10px;font-size:10px;background:${statusBg};color:#fff">${t.status}</span></td>
        </tr>`;
    }).join("") : `<tr><td colspan="6" class="text-muted text-center">No open tasks.</td></tr>`;

    wrapper.html(`
        <table class="table table-bordered table-condensed" style="font-size:12px;margin-bottom:0">
            <thead style="background:#f7f7f7">
                <tr>
                    <th>Task</th><th>Subject</th><th>Priority</th>
                    <th>Assignee</th><th>Due Date</th><th>Status</th>
                </tr>
            </thead>
            <tbody>${rows}</tbody>
        </table>
    `);
}
