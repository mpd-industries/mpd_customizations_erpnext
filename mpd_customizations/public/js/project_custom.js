// Meetings now live on the project board (/boards). These buttons are the way in.
frappe.ui.form.on("Project", {
	refresh(frm) {
		if (frm.is_new()) return;
		const board = `/boards/p/${encodeURIComponent(frm.doc.name)}`;

		frm.add_custom_button(__("Start Meeting"), async () => {
			const r = await frappe.call({
				method: "mpd_customizations.meeting_notes.api.start_meeting",
				args: { project: frm.doc.name },
				freeze: true,
			});
			if (r.message) {
				window.location.href = `${board}?meeting=${encodeURIComponent(r.message.name)}&record=1`;
			}
		}).addClass("btn-primary");

		frm.add_custom_button(__("Open Board"), () => {
			window.location.href = board;
		});
	},
});
