// For Costing Approvers a costing opens in the Costing Workbench; everyone else gets the form.
const in_workbench = () => frappe.user.has_role(["Costing Approver", "System Manager"]);

frappe.listview_settings["Pricing Calculation"] = {
	onload(listview) {
		if (!in_workbench()) return;
		listview.page.set_primary_action(__("New Costing"), () => frappe.set_route("costing", "new"), "add");
	},
	get_form_link(doc) {
		if (!in_workbench()) return frappe.utils.get_form_link("Pricing Calculation", doc.name);
		return `/desk/costing/${encodeURIComponent(doc.name)}`;
	},
};
