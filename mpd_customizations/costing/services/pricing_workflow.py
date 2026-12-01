"""Pricing approval workflow and rate-conflict checks.

The whitelisted endpoints in costing/api/costing.py check permissions and
delegate here.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_years, getdate, now_datetime, today

STANDARD_COSTED_PRICE_LIST = "Standard Costed"
QUOTE_VALIDITY_DAYS = 14


def select_combination(pricing_calculation_name: str, bom: str):
	raw_str = frappe.db.get_value("Pricing Calculation", pricing_calculation_name, "costing_raw")
	raw = frappe.parse_json(raw_str or "{}")
	combos = raw.get("combinations", [])

	selected = None
	for c in combos:
		c["is_selected"] = c["bom"] == bom
		if c["bom"] == bom:
			selected = c

	if not selected:
		frappe.throw(frappe._(f"BOM {bom} not found in costing data — please re-evaluate."))

	doc = frappe.get_doc("Pricing Calculation", pricing_calculation_name)
	new_mode = (
		"Ready to Quote"
		if selected["status"] in ("Ready to Quote", "Indicative — Rates Expired")
		else doc.mode
	)
	selling_price = selected.get("selling_price_per_kg") or selected["total_cost_per_kg"]

	frappe.db.set_value(
		"Pricing Calculation",
		pricing_calculation_name,
		{
			"costing_raw": frappe.as_json(raw),
			"selected_combination": bom,
			"confirmed_selling_price_per_kg": selling_price,
			"mode": new_mode,
		},
	)

	if doc.pricing_request:
		qty = frappe.db.get_value("Pricing Request", doc.pricing_request, "quantity_kg") or 0
		frappe.db.set_value(
			"Pricing Request",
			doc.pricing_request,
			{
				"status": new_mode,
				"confirmed_price_per_kg": selling_price,
				"total_price": qty * selling_price,
			},
		)

	return {"selling_price_per_kg": selling_price, "mode": new_mode}


def check_rate_conflict(
	item: str, supplier: str, city: str, valid_from: str, valid_to: str = None, exclude_name: str = None
):
	filters = {"item": item, "supplier": supplier, "city": city, "docstatus": 1}
	if exclude_name:
		filters["name"] = ["!=", exclude_name]

	existing = frappe.get_all(
		"Material Rate",
		filters=filters,
		fields=["name", "valid_from", "valid_to"],
	)

	vf = getdate(valid_from)
	vt = getdate(valid_to) if valid_to else None
	far_future = getdate(add_years(now_datetime(), 100))
	vt_cmp = vt if vt else far_future

	conflicts = []
	for e in existing:
		et_cmp = getdate(e.valid_to) if e.valid_to else far_future
		ef = getdate(e.valid_from)
		if ef < vt_cmp and et_cmp > vf:
			conflicts.append({"name": e.name, "valid_from": str(e.valid_from), "valid_to": str(e.valid_to)})

	return {"has_conflict": bool(conflicts), "conflicts": conflicts}


def approve_customer_product(name: str):
	doc = frappe.get_doc("Customer Product", name)
	if doc.status != "Formulations Added":
		frappe.throw(
			_(
				"Customer Product must be in 'Formulations Added' status to approve. Current status: {0}"
			).format(doc.status or "Draft")
		)
	if not doc.margin_type or not doc.margin_rate:
		frappe.throw(_("Margin type and rate are required before approval."))

	doc.status = "Approved"
	doc.approved_by = frappe.session.user
	doc.approved_on = now_datetime()
	doc.save()

	return {"success": True, "status": doc.status}


def submit_for_approval(pricing_calculation_name: str):
	"""Sends a worked costing to the approver: submits its Pricing Request as Pending Approval."""
	pc = frappe.get_doc("Pricing Calculation", pricing_calculation_name)
	if pc.mode != "Ready to Quote" or not pc.selected_combination:
		frappe.throw(_("Select a formulation before submitting for approval."))
	raw = frappe.parse_json(pc.costing_raw or "{}") or {}
	combo = next((c for c in raw.get("combinations") or [] if c.get("bom") == pc.selected_combination), None)
	if combo and combo.get("status") == "Indicative — Rates Missing":
		frappe.throw(_("Some rates are missing, so this price is only indicative. Add them, then submit."))
	if not pc.pricing_request:
		return {"success": True, "status": pc.mode}

	pr = frappe.get_doc("Pricing Request", pc.pricing_request)
	if pr.docstatus == 0:
		pr.status = "Ready to Quote"
		pr.submit()  # before_submit moves it to Pending Approval
	elif pr.status != "Pending Approval":
		frappe.db.set_value("Pricing Request", pr.name, "status", "Pending Approval")
	return {"success": True, "status": "Pending Approval"}


def approve_pricing_calculation(pricing_calculation_name: str):
	"""The only approval path: the workbench and both forms call this."""
	pc = frappe.get_doc("Pricing Calculation", pricing_calculation_name)
	if not pc.selected_combination:
		frappe.throw(_("Select a formulation before approving."))
	if not pc.valid_until:
		pc.valid_until = add_days(today(), QUOTE_VALIDITY_DAYS)
	pc.mode = "Approved"
	pc.rejection_reason = ""
	pc.submit()  # sets docstatus=1, fires before_submit validation

	if pc.pricing_request:
		frappe.db.set_value(
			"Pricing Request", pc.pricing_request, {"status": "Approved", "rejection_reason": ""}
		)
		pr_docstatus = frappe.db.get_value("Pricing Request", pc.pricing_request, "docstatus")
		if pr_docstatus == 0:
			frappe.db.set_value("Pricing Request", pc.pricing_request, "docstatus", 1)

	_upsert_standard_costed_price(pc)

	return {"success": True}


def _upsert_standard_costed_price(pc):
	if not frappe.db.exists("Price List", STANDARD_COSTED_PRICE_LIST):
		return

	rate = pc.confirmed_selling_price_per_kg
	# Customer quotes have no item on the calculation: price the selected formulation's product.
	item = pc.item or frappe.db.get_value("BOM", pc.selected_combination, "item")
	if not rate or not item:
		return

	uom = frappe.db.get_value("Item", item, "stock_uom") or "Kg"
	valid_from = today()
	valid_upto = pc.valid_until

	existing = frappe.db.get_value(
		"Item Price",
		{"item_code": item, "price_list": STANDARD_COSTED_PRICE_LIST, "uom": uom},
		"name",
	)

	if existing:
		frappe.db.set_value(
			"Item Price",
			existing,
			{
				"price_list_rate": rate,
				"valid_from": valid_from,
				"valid_upto": valid_upto,
				"reference": pc.name,
			},
		)
	else:
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": item,
				"price_list": STANDARD_COSTED_PRICE_LIST,
				"uom": uom,
				"price_list_rate": rate,
				"valid_from": valid_from,
				"valid_upto": valid_upto,
				"reference": pc.name,
			}
		).insert(ignore_permissions=True)


def reject_pricing_calculation(pricing_calculation_name: str, reason: str = ""):
	pc = frappe.get_doc("Pricing Calculation", pricing_calculation_name)
	if pc.docstatus != 0:
		frappe.throw(_("An approved costing cannot be rejected. Cancel it first."))
	frappe.db.set_value(
		"Pricing Calculation", pricing_calculation_name, {"mode": "Rejected", "rejection_reason": reason}
	)

	if pc.pricing_request:
		frappe.db.set_value(
			"Pricing Request", pc.pricing_request, {"status": "Rejected", "rejection_reason": reason}
		)

	return {"success": True}
