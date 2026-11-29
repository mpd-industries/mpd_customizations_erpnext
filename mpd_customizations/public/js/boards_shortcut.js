// Ctrl+Shift+M anywhere in desk: open the Projects board. On a Project form it
// opens that project's board directly.
$(document).on("app_ready", () => {
	frappe.ui.keys.add_shortcut({
		shortcut: "ctrl+shift+m",
		description: __("Open project boards / meetings"),
		ignore_inputs: true,
		action: () => {
			const frm = window.cur_frm;
			if (frm && frm.doctype === "Project" && !frm.is_new()) {
				window.location.href = `/boards/p/${encodeURIComponent(frm.doc.name)}`;
			} else if (frm && frm.doctype === "Meeting Note" && frm.doc.project && !frm.is_new()) {
				window.location.href = `/boards/p/${encodeURIComponent(frm.doc.project)}?meeting=${encodeURIComponent(frm.doc.name)}`;
			} else {
				window.location.href = "/boards";
			}
		},
	});
});
