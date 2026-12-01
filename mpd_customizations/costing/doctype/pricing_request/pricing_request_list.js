// Costing Approvers start and work costings in the Costing Workbench; everyone else uses the form.
frappe.listview_settings["Pricing Request"] = {
	onload(listview) {
		if (!frappe.user.has_role(["Costing Approver", "System Manager"])) return;
		listview.page.set_primary_action(__("New Costing"), () => frappe.set_route("costing", "new"), "add");
		listview.page.add_inner_button(__("Costing Workbench"), () => frappe.set_route("costing"));
	},
};
