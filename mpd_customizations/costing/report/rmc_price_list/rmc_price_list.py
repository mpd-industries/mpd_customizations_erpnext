"""One month's RMC price list as a report, for filtering and Excel export."""

import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	name = filters.rmc_price_list or frappe.db.get_value("RMC Price List", {}, "name", order_by="month desc")
	if not name:
		return _columns(), []
	item_filters = {"parent": name, "parenttype": "RMC Price List"}
	if not filters.all_formulations:
		item_filters["is_default"] = 1
	rows = frappe.get_all(
		"RMC Price List Item",
		filters=item_filters,
		fields=[
			"item",
			"item_label",
			"item_group",
			"formulation_id",
			"bom",
			"is_default",
			"uom",
			"rmc_per_unit",
			"prev_rmc_per_unit",
			"change_pct",
			"gross_rm_per_unit",
			"process_loss_pct",
			"rates_material_rate",
			"rates_purchase",
			"rates_purchase_order",
			"rates_expired",
			"rates_alternative",
			"rates_formulation",
			"rates_missing",
			"missing_items",
			"warning",
		],
		order_by="item_label asc, is_default desc",
	)
	return _columns(), rows


def _columns():
	return [
		{"fieldname": "item", "label": _("Product"), "fieldtype": "Link", "options": "Item", "width": 120},
		{"fieldname": "item_label", "label": _("Product Name"), "fieldtype": "Data", "width": 260},
		{
			"fieldname": "item_group",
			"label": _("Item Group"),
			"fieldtype": "Link",
			"options": "Item Group",
			"width": 120,
		},
		{"fieldname": "formulation_id", "label": _("Formulation"), "fieldtype": "Data", "width": 120},
		{"fieldname": "bom", "label": _("BOM"), "fieldtype": "Link", "options": "BOM", "width": 150},
		{"fieldname": "is_default", "label": _("Default"), "fieldtype": "Check", "width": 70},
		{"fieldname": "uom", "label": _("Per"), "fieldtype": "Data", "width": 60},
		{"fieldname": "rmc_per_unit", "label": _("RMC"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "prev_rmc_per_unit", "label": _("Last Month"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "change_pct", "label": _("Change %"), "fieldtype": "Percent", "width": 90},
		{
			"fieldname": "gross_rm_per_unit",
			"label": _("RM Before Loss"),
			"fieldtype": "Currency",
			"width": 120,
		},
		{"fieldname": "process_loss_pct", "label": _("Process Loss %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "rates_material_rate", "label": _("Quoted"), "fieldtype": "Int", "width": 70},
		{"fieldname": "rates_purchase", "label": _("Last Paid"), "fieldtype": "Int", "width": 80},
		{"fieldname": "rates_purchase_order", "label": _("PO"), "fieldtype": "Int", "width": 60},
		{"fieldname": "rates_expired", "label": _("Expired"), "fieldtype": "Int", "width": 70},
		{"fieldname": "rates_alternative", "label": _("Alternative"), "fieldtype": "Int", "width": 90},
		{"fieldname": "rates_formulation", "label": _("Own BOM"), "fieldtype": "Int", "width": 80},
		{"fieldname": "rates_missing", "label": _("Missing"), "fieldtype": "Int", "width": 70},
		{
			"fieldname": "missing_items",
			"label": _("Missing Raw Materials"),
			"fieldtype": "Small Text",
			"width": 250,
		},
		{"fieldname": "warning", "label": _("Check"), "fieldtype": "Small Text", "width": 250},
	]
