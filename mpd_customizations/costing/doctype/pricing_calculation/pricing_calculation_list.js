// A costing opens in the Costing Workbench; the form stays one click away from there.
frappe.listview_settings["Pricing Calculation"] = {
	onload(listview) {
		listview.page.set_primary_action(__("New Costing"), () => frappe.set_route("costing", "new"), "add");
	},
	get_form_link(doc) {
		return `/app/costing/${encodeURIComponent(doc.name)}`;
	},
};
