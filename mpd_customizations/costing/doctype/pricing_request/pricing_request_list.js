// New costings start in the Costing Workbench, which creates the request and its calculation.
frappe.listview_settings["Pricing Request"] = {
	onload(listview) {
		listview.page.set_primary_action(__("New Costing"), () => frappe.set_route("costing", "new"), "add");
		listview.page.add_inner_button(__("Costing Workbench"), () => frappe.set_route("costing"));
	},
};
