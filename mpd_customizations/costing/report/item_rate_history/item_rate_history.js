// Copyright (c) 2026, MPD Industries and contributors

frappe.query_reports["Item Rate History"] = {
	filters: [
		{ fieldname: "item", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "city", label: __("City"), fieldtype: "Link", options: "City" },
		{ fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier" },
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nAll\nCurrent\nExpired\nPending\nCancelled",
		},
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
	],
	onload(report) {
		report.page.add_inner_button(__("Open in Costing"), () => {
			const item = report.get_filter_value("item");
			frappe.set_route(item ? ["costing", "rm", item] : ["costing", "rm"]);
		});
	},
};
