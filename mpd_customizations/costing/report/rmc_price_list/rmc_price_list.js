frappe.query_reports["RMC Price List"] = {
	filters: [
		{ fieldname: "rmc_price_list", label: __("Month"), fieldtype: "Link", options: "RMC Price List" },
		{ fieldname: "all_formulations", label: __("Every formulation"), fieldtype: "Check" },
	],
	onload(report) {
		if (frappe.user.has_role(["Costing Approver", "System Manager"])) {
			report.page.add_inner_button(__("Open in Costing"), () => frappe.set_route("costing", "rmc"));
		}
	},
};
