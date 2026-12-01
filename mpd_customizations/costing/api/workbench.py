"""The Costing Workbench API: one view model per screen, edits applied in one round trip.

The Vue island at /app/costing (costing_ui/) is the only caller. Every method checks the
caller's permission on the documents it reads or writes; the engine and workflow services
then run as they do for the desk forms.
"""

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import cint, flt, today

from mpd_customizations.costing.services import rm_insights
from mpd_customizations.costing.services.config import get_config
from mpd_customizations.costing.services.costing_engine import CostingEngine, find_selected_combo
from mpd_customizations.costing.services.rate_source_registry import get_default_registry

PC = "Pricing Calculation"
PR = "Pricing Request"
APPROVER_ROLES = {"Costing Approver", "System Manager"}
# Who may use the workbench: the people who decide the margin.
WORKBENCH_ROLES = APPROVER_ROLES


def _check_workbench_access():
	if not set(frappe.get_roles()) & WORKBENCH_ROLES:
		frappe.throw(_("The Costing Workbench is for Costing Approvers."), frappe.PermissionError)


# ── Home ─────────────────────────────────────────────────────────────────────


@frappe.whitelist()
def get_home():
	_check_workbench_access()
	frappe.has_permission(PC, "read", throw=True)
	fields = [
		"name",
		"pricing_request",
		"customer_product_ref",
		"customer",
		"customer_product_code",
		"item",
		"item_name",
		"processor",
		"city",
		"mode",
		"docstatus",
		"confirmed_selling_price_per_kg",
		"selected_combination",
		"valid_until",
		"modified",
		"owner",
	]
	open_calcs = frappe.get_list(
		PC,
		filters={"docstatus": 0, "mode": ["not in", ["Rejected"]]},
		fields=fields,
		order_by="modified desc",
		limit=30,
	)
	approved = frappe.get_list(PC, filters={"docstatus": 1}, fields=fields, order_by="modified desc", limit=8)
	rows = open_calcs + approved
	_attach_request_info(rows)
	_attach_labels(rows)

	waiting = []
	if frappe.has_permission("Material Rate", "read"):
		waiting = frappe.get_all(
			"Material Rate",
			filters={"docstatus": 0, "requested_on": ["is", "set"]},
			fields=["name", "item", "item_name", "city", "priority", "requested_on", "pricing_calculation"],
			order_by="requested_on desc",
			limit=50,
		)

	movers = []
	summary = rm_insights.rm_summary(rm_insights.bom_raw_materials())
	for v in summary.values():
		if v.get("change_30d_pct") is not None and abs(v["change_30d_pct"]) >= 0.5:
			movers.append(_mover_row(v))
	movers.sort(key=lambda m: abs(m["change_30d_pct"]), reverse=True)

	return {
		"open": open_calcs,
		"pending_approval": [r for r in open_calcs if r.get("request_status") == "Pending Approval"],
		"approved": approved,
		"waiting_rates": waiting,
		"movers": movers[:8],
		"perms": _perms(),
	}


def _mover_row(v):
	return {
		"item": v["item"],
		"label": v["label"],
		"stock_uom": v.get("stock_uom"),
		"change_30d_pct": v["change_30d_pct"],
		"spark": v["spark"],
		"price": (v.get("last_purchase") or {}).get("rate")
		or (v.get("material_rate") or {}).get("delivered_rate"),
	}


# ── New costing ──────────────────────────────────────────────────────────────


@frappe.whitelist()
def search_products(txt: str = ""):
	_check_workbench_access()
	frappe.has_permission(PR, "create", throw=True)
	like = f"%{txt}%"
	out = []
	cp_rows = frappe.get_list(
		"Customer Product",
		filters={"is_active": 1},
		or_filters=[
			["customer_product_code", "like", like],
			["customer_product_label", "like", like],
			["customer_name", "like", like],
			["product_description", "like", like],
		]
		if txt
		else None,
		fields=["name", "customer_product_code", "customer_product_label", "customer_name", "status"],
		order_by="modified desc",
		limit=15,
	)
	for r in cp_rows:
		out.append(
			{
				"type": "customer_product",
				"name": r.name,
				"title": r.customer_product_label or r.customer_product_code,
				"subtitle": r.customer_name,
				"status": r.status,
				"can_cost": r.status == "Approved",
			}
		)

	bom = frappe.qb.DocType("BOM")
	item = frappe.qb.DocType("Item")
	q = (
		frappe.qb.from_(bom)
		.join(item)
		.on(item.name == bom.item)
		.where((bom.docstatus == 1) & (bom.is_active == 1))
		.select(item.name, item.item_name, item.custom_item_label)
		.distinct()
		.limit(15)
	)
	if txt:
		q = q.where(item.name.like(like) | item.item_name.like(like) | item.custom_item_label.like(like))
	for r in q.run(as_dict=True):
		out.append(
			{
				"type": "item",
				"name": r.name,
				"title": r.custom_item_label or r.item_name or r.name,
				"subtitle": _("Product (no customer)"),
				"status": "",
				"can_cost": True,
			}
		)
	return out


@frappe.whitelist()
def get_new_context(customer_product: str | None = None, item: str | None = None):
	_check_workbench_access()
	frappe.has_permission(PR, "create", throw=True)
	if not customer_product and not item:
		frappe.throw(_("Pick a customer product or a product."))

	ctx = {"customer_product": None, "product": None}
	if customer_product:
		cp = frappe.get_doc("Customer Product", customer_product)
		cp.check_permission("read")
		bom_names = [f.bom for f in cp.formulations]
		ctx["customer_product"] = {
			"name": cp.name,
			"status": cp.status,
			"customer": cp.customer,
			"customer_name": cp.customer_name,
			"code": cp.customer_product_code,
			"label": cp.customer_product_label,
			"description": cp.product_description,
			"packaging_material": cp.packaging_material,
			"fill_quantity_kg": cp.fill_quantity_kg,
			"delivery_city": cp.delivery_city,
			"delivery_country": cp.delivery_country,
			"is_export": cp.is_export,
			"incoterms": cp.incoterms,
			"credit_days": cp.credit_days,
			"transport_mode": cp.transport_mode,
			"margin_type": cp.margin_type,
			"margin_rate": cp.margin_rate,
			"notes": cp.additional_notes,
			"commissions": [
				{"description": c.description, "commission_type": c.commission_type, "rate": c.rate}
				for c in cp.commissions
			],
		}
		history_filters = {"customer_product_ref": customer_product}
	else:
		bom_names = frappe.get_all(
			"BOM", filters={"item": item, "is_active": 1, "docstatus": 1}, pluck="name"
		)
		history_filters = {"item": item}

	formulations = _formulations(bom_names)
	solids = next((f["solids"] for f in formulations if f["solids"]), None)
	if item:
		info = rm_insights.item_info([item]).get(item, {})
		ctx["product"] = {**info, "solids": solids}

	history = frappe.get_list(
		PC,
		filters=history_filters,
		fields=[
			"name",
			"pricing_request",
			"mode",
			"docstatus",
			"processor",
			"processor_name",
			"city",
			"selected_combination",
			"confirmed_selling_price_per_kg",
			"valid_until",
			"creation",
			"margin_type",
			"margin_rate",
			"solids_content_pct",
		],
		order_by="creation desc",
		limit=25,
	)
	_attach_request_info(history)
	fid = {f["bom"]: f["formulation_id"] for f in formulations}
	for h in history:
		h["formulation_id"] = fid.get(h.selected_combination) or h.selected_combination

	reusable = [h for h in history if h.mode != "Rejected"]
	approved = [h for h in history if h.mode == "Approved"]
	suggested = (approved or reusable or [None])[0]
	last = history[0] if history else None

	return {
		**ctx,
		"formulations": formulations,
		"history": history,
		"suggested_copy_from": suggested.name if suggested else None,
		"last_approved": approved[0] if approved else None,
		"defaults": {
			"processor": (suggested or last or {}).get("processor") if (suggested or last) else None,
			"solids_content_pct": solids or (last.solids_content_pct if last else None),
			"quantity_kg": (last or {}).get("quantity_kg") if last else None,
			"priority": "Normal",
		},
		"processors": frappe.get_all("Processor", fields=["name", "city", "default_rm_warehouse"]),
	}


def _formulations(bom_names):
	if not bom_names:
		return []
	boms = frappe.get_all(
		"BOM",
		filters={"name": ["in", bom_names]},
		fields=[
			"name",
			"item",
			"is_active",
			"docstatus",
			"custom_formulation_id",
			"custom_formulation_description",
			"process_loss_percentage",
		],
	)
	items = rm_insights.item_info(list({b.item for b in boms}))
	solids = dict(
		frappe.get_all(
			"Item",
			filters={"name": ["in", list(items)]},
			fields=["name", "custom_solids_content_pct"],
			as_list=True,
		)
	)
	return [
		{
			"bom": b.name,
			"item": b.item,
			"item_label": items.get(b.item, {}).get("label", b.item),
			"formulation_id": b.custom_formulation_id or b.name,
			"description": b.custom_formulation_description,
			"process_loss_pct": b.process_loss_percentage,
			"solids": solids.get(b.item),
			"active": bool(b.is_active and b.docstatus == 1),
		}
		for b in boms
	]


@frappe.whitelist(methods=["POST"])
def create_costing(data, copy_from: str | None = None, start_fresh: int = 0):
	"""Creates the Pricing Request (which creates and evaluates its calculation)."""
	_check_workbench_access()
	data = frappe.parse_json(data)
	pr = frappe.get_doc(
		{
			"doctype": PR,
			"customer_product": data.get("customer_product"),
			"product": data.get("item") if not data.get("customer_product") else None,
			"processor": data.get("processor"),
			"quantity_kg": flt(data.get("quantity_kg")),
			"solids_content_pct": flt(data.get("solids_content_pct")) or None,
			"priority": data.get("priority") or "Normal",
			"notes": data.get("notes"),
		}
	)
	pr.flags.copy_from = copy_from
	pr.flags.start_fresh = cint(start_fresh)
	pr.insert()
	return {
		"pricing_request": pr.name,
		"pricing_calculation": pr.pricing_calculation
		or frappe.db.get_value(PR, pr.name, "pricing_calculation"),
	}


# ── Worksheet ────────────────────────────────────────────────────────────────


@frappe.whitelist()
def get_worksheet(name: str):
	_check_workbench_access()
	doc = frappe.get_doc(PC, name)
	doc.check_permission("read")
	return _worksheet(doc)


@frappe.whitelist(methods=["POST"])
def recalculate(name: str):
	_check_workbench_access()
	doc = frappe.get_doc(PC, name)
	_check_editable(doc)
	_evaluate(name)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def update_worksheet(name: str, changes):
	"""Applies the user's edits, saves once, re-costs, and returns the new worksheet."""
	_check_workbench_access()
	changes = frappe.parse_json(changes) or {}
	doc = frappe.get_doc(PC, name)
	_check_editable(doc)

	if changes.get("revert_all"):
		_revert_all(doc)
	if "processor" in changes:
		_apply_processor(doc, changes["processor"])
	_apply_params(doc, changes.get("params") or {})
	_apply_rates(doc, changes.get("rates") or [])
	_apply_rows(doc, "scrap_lines", "item", changes.get("scrap") or [], ("rate_per_kg", "notes"))
	if "charges" in changes:
		doc.set("additional_charges", [])
		for c in changes["charges"] or []:
			if c.get("description"):
				doc.append(
					"additional_charges",
					{
						"description": c["description"],
						"basis": c.get("basis") or "Per kg of Output",
						"rate": flt(c.get("rate")),
					},
				)
	_apply_processing(doc, changes.get("processing"))
	_apply_rows(
		doc,
		"packaging_lines",
		"name",
		changes.get("packaging") or [],
		("working_rate_per_unit", "override_reason"),
		revert={"working_rate_per_unit": "fetched_rate_per_unit"},
	)
	_apply_rows(
		doc,
		"delivery_lines",
		"name",
		changes.get("delivery") or [],
		("working_freight_per_kg", "override_reason"),
		revert={"working_freight_per_kg": "fetched_freight_per_kg"},
	)

	doc.save()
	_evaluate(name)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def select_formulation(name: str, bom: str):
	_check_workbench_access()
	from mpd_customizations.costing.services.pricing_workflow import select_combination

	doc = frappe.get_doc(PC, name)
	_check_editable(doc)
	select_combination(name, bom)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def submit_for_approval(name: str):
	_check_workbench_access()
	from mpd_customizations.costing.services.pricing_workflow import submit_for_approval as _submit

	doc = frappe.get_doc(PC, name)
	_check_editable(doc)
	_submit(name)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def submit_costing(name: str):
	"""Finishes the costing: submits it (and its request) so it can no longer change."""
	_check_workbench_access()
	from mpd_customizations.costing.services.pricing_workflow import approve_pricing_calculation

	_check_approver()
	doc = frappe.get_doc(PC, name)
	if doc.docstatus != 0:
		frappe.throw(_("This costing is already submitted."))
	approve_pricing_calculation(name)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def cancel_costing(name: str):
	"""Voids a submitted costing. To change it, make a new costing from it."""
	_check_workbench_access()
	from mpd_customizations.costing.services.pricing_workflow import cancel_pricing_calculation

	_check_approver()
	cancel_pricing_calculation(name)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def approve(name: str):
	_check_workbench_access()
	from mpd_customizations.costing.services.pricing_workflow import approve_pricing_calculation

	_check_approver()
	approve_pricing_calculation(name)
	return _worksheet(frappe.get_doc(PC, name))


@frappe.whitelist(methods=["POST"])
def reject(name: str, reason: str):
	_check_workbench_access()
	from mpd_customizations.costing.services.pricing_workflow import reject_pricing_calculation

	_check_approver()
	if not (reason or "").strip():
		frappe.throw(_("Give a reason for rejecting."))
	reject_pricing_calculation(name, reason.strip())
	return _worksheet(frappe.get_doc(PC, name))


def _check_editable(doc):
	doc.check_permission("write")
	if doc.docstatus != 0:
		frappe.throw(_("This costing is approved and can no longer be changed. Start a new one from it."))


def _check_approver():
	if not set(frappe.get_roles()) & APPROVER_ROLES:
		frappe.throw(_("Only Costing Approvers can approve or reject."), frappe.PermissionError)


def _evaluate(name):
	CostingEngine(get_default_registry(), get_config()).evaluate(name, "workbench")


def _apply_processor(doc, processor):
	"""Sets or changes the processor: its city, processing charge and dispatch point come with it."""
	processor = processor or None
	if processor == (doc.processor or None):
		return
	info = (
		frappe.db.get_value("Processor", processor, ["processor_name", "city"], as_dict=True)
		if processor
		else {}
	)
	doc.processor = processor
	doc.processor_name = (info or {}).get("processor_name") or ""
	doc.city = (info or {}).get("city") or ""
	# Re-fetched for the new processor on the evaluation that follows.
	doc.set("processing_lines", [])
	doc.set("delivery_lines", [])
	if doc.pricing_request:
		frappe.db.set_value(PR, doc.pricing_request, {"processor": processor, "city": doc.city})


def _apply_params(doc, params):
	allowed = {
		"customer_credit_rate_pct": flt,
		"margin_type": str,
		"margin_rate": flt,
		"solids_content_pct": flt,
		"preferred_bom": str,
	}
	if not doc.customer_product_ref:
		# Customer quotes take credit days from the Customer Product.
		allowed["credit_days"] = cint
	for key, cast in allowed.items():
		if key in params:
			doc.set(key, cast(params[key]) if params[key] not in (None, "") else None)


def _apply_rates(doc, rates):
	by_item = {rl.item: rl for rl in doc.rate_lines}
	for r in rates:
		rl = by_item.get(r.get("item"))
		if not rl:
			continue
		if r.get("revert"):
			rl.working_rate = rl.fetched_rate
			rl.working_supplier_credit_days = rl.fetched_supplier_credit_days
			rl.override_reason = ""
			continue
		if "working_rate" in r:
			rl.working_rate = flt(r["working_rate"])
		if "working_supplier_credit_days" in r:
			rl.working_supplier_credit_days = cint(r["working_supplier_credit_days"])
		if "override_reason" in r:
			rl.override_reason = r["override_reason"] or ""


def _apply_rows(doc, table, key, edits, fields, revert=None):
	rows = {row.get(key): row for row in doc.get(table) or []}
	for e in edits:
		row = rows.get(e.get(key))
		if not row:
			continue
		if e.get("revert") and revert:
			for working, fetched in revert.items():
				row.set(working, row.get(fetched) or 0)
			row.set("override_reason", "")
			continue
		for f in fields:
			if f in e:
				row.set(f, e[f])


def _apply_processing(doc, processing):
	if not processing or not doc.processing_lines:
		return
	pl = doc.processing_lines[0]
	if processing.get("revert"):
		pl.working_charge_per_kg = pl.fetched_charge_per_kg
		pl.working_freight_per_unit = pl.fetched_freight_per_unit
		pl.working_includes_outward_freight = pl.fetched_includes_outward_freight
		pl.override_reason = ""
		return
	for f in (
		"working_charge_per_kg",
		"working_freight_per_unit",
		"working_includes_outward_freight",
		"override_reason",
	):
		if f in processing:
			pl.set(f, processing[f])


def _revert_all(doc):
	for rl in doc.rate_lines:
		rl.working_rate = rl.fetched_rate
		rl.working_supplier_credit_days = rl.fetched_supplier_credit_days
		rl.override_reason = ""
	for pl in doc.processing_lines:
		pl.working_charge_per_kg = pl.fetched_charge_per_kg
		pl.working_freight_per_unit = pl.fetched_freight_per_unit
		pl.working_includes_outward_freight = pl.fetched_includes_outward_freight
		pl.override_reason = ""
	for pk in doc.packaging_lines:
		pk.working_rate_per_unit = pk.fetched_rate_per_unit or 0
		pk.override_reason = ""
	for dl in doc.delivery_lines:
		dl.working_freight_per_kg = dl.fetched_freight_per_kg or 0
		dl.override_reason = ""
	if doc.fetched_customer_credit_rate_pct:
		doc.customer_credit_rate_pct = doc.fetched_customer_credit_rate_pct


# ── Worksheet view model ─────────────────────────────────────────────────────

# The price build-up, in the order it is added up. `sign` flips credits so the bar reads right.
HEADS = (
	("gross_rm", "Raw materials", "gross_rm_cost_per_kg"),
	("process_loss", "Process loss", "process_loss_amount_per_kg"),
	("scrap", "Scrap credit", "scrap_credits_per_kg"),
	("processing", "Processing", "processing_cost_per_kg"),
	("packaging", "Packaging", "packaging_cost_per_kg"),
	("freight", "Freight", None),
	("additional", "Additional charges", "additional_charges_per_kg"),
	("credit", "Credit charge", "credit_charge_per_kg"),
	("commission", "Commission", "commission_per_kg"),
	("margin", "Margin", "margin_per_kg"),
)


def _heads(combo):
	if not combo:
		return []
	out = []
	for key, label, field in HEADS:
		if key == "freight":
			amount = flt(combo.get("outward_freight_per_kg")) + flt(combo.get("delivery_cost_per_kg"))
		elif key == "gross_rm" and combo.get("gross_rm_cost_per_kg") is None:
			amount = flt(combo.get("rm_cost_per_kg"))  # costings from before the split
		else:
			amount = flt(combo.get(field))
		out.append({"key": key, "label": label, "amount": amount})
	return out


def _worksheet(doc):
	raw = frappe.parse_json(doc.costing_raw or "{}") or {}
	combos = raw.get("combinations") or []
	selected = find_selected_combo(combos, doc.selected_combination)
	pr = (
		frappe.db.get_value(
			PR,
			doc.pricing_request,
			[
				"name",
				"status",
				"docstatus",
				"quantity_kg",
				"priority",
				"notes",
				"previous_pricing_ref",
				"total_price",
			],
			as_dict=True,
		)
		if doc.pricing_request
		else None
	) or {}

	items = [rl.item for rl in doc.rate_lines]
	rm = rm_insights.rm_summary(items + [sl.item for sl in doc.scrap_lines], doc.city)
	processor_wh = (
		frappe.db.get_value("Processor", doc.processor, "default_rm_warehouse") if doc.processor else None
	)
	stock_at_processor = {}
	if processor_wh and items:
		stock_at_processor = dict(
			frappe.get_all(
				"Bin",
				filters={"warehouse": processor_wh, "item_code": ["in", items]},
				fields=["item_code", "actual_qty"],
				as_list=True,
			)
		)

	previous = _previous(pr.get("previous_pricing_ref"), selected)
	cp = None
	if doc.customer_product_ref:
		cp = frappe.db.get_value(
			"Customer Product",
			doc.customer_product_ref,
			[
				"name",
				"customer_name",
				"customer_product_label",
				"customer_product_code",
				"credit_days",
				"margin_type",
				"margin_rate",
				"incoterms",
				"transport_mode",
				"delivery_city",
			],
			as_dict=True,
		)
		cp["commissions"] = frappe.get_all(
			"Customer Product Commission",
			filters={"parent": doc.customer_product_ref, "parenttype": "Customer Product"},
			fields=["description", "commission_type", "rate"],
		)

	pending_rates = frappe.get_all(
		"Material Rate",
		filters={"pricing_calculation": doc.name, "docstatus": 0},
		fields=["name", "item", "city", "priority"],
	)

	status = pr.get("status") or doc.mode
	if doc.docstatus == 2:
		status = "Cancelled"
	elif doc.docstatus == 1:
		status = "Submitted"
	elif doc.mode == "Rejected":
		status = "Rejected"

	return {
		"name": doc.name,
		"header": {
			"title": (cp or {}).get("customer_product_label")
			or doc.item_name
			or doc.customer_product_code
			or doc.item,
			"customer": doc.customer,
			"customer_name": (cp or {}).get("customer_name"),
			"customer_product": doc.customer_product_ref,
			"customer_product_code": doc.customer_product_code,
			"item": doc.item,
			"processor": doc.processor,
			"processor_name": doc.processor_name,
			"processor_warehouse": processor_wh,
			"city": doc.city,
			"solids_content_pct": doc.solids_content_pct,
			"is_export": doc.is_export,
			"status": status,
			"mode": doc.mode,
			"docstatus": doc.docstatus,
			"selling_price": flt(doc.confirmed_selling_price_per_kg),
			"valid_until": str(doc.valid_until) if doc.valid_until else None,
			"last_evaluated_on": str(doc.last_evaluated_on) if doc.last_evaluated_on else None,
			"switch_alert": doc.formulation_switch_alert,
			"rejection_reason": doc.get("rejection_reason"),
			"request": pr,
			"modified": str(doc.modified),
		},
		"customer_product": cp,
		"combinations": [_combo_view(c) for c in combos],
		"selected_bom": selected.get("bom") if selected else None,
		"rate_lines": [
			{
				"item": rl.item,
				"supplier": rl.supplier,
				"rate_source_ref": rl.rate_source_ref,
				"rate_source_type": rl.get("rate_source_type") or "Material Rate",
				"alternative_item": rl.get("alternative_item"),
				"fetched_rate": flt(rl.fetched_rate),
				"working_rate": flt(rl.working_rate),
				"fetched_credit_days": cint(rl.fetched_supplier_credit_days),
				"working_credit_days": cint(rl.working_supplier_credit_days),
				"freshness": rl.rate_freshness or "Missing",
				"override_reason": rl.override_reason,
				"is_overridden": round(flt(rl.working_rate), 2) != round(flt(rl.fetched_rate), 2),
				"rate_valid_to": rl.rate_valid_to,
				"previous_rate": flt(rl.last_working_rate),
				"quote_count": cint(rl.market_rate_count),
				"quote_avg": flt(rl.market_rate_avg),
				"stock_at_processor": flt(stock_at_processor.get(rl.item)),
			}
			for rl in doc.rate_lines
		],
		"rm": rm,
		"scrap_lines": [
			{
				"item": s.item,
				"label": rm.get(s.item, {}).get("label", s.item_name),
				"uom": s.uom,
				"rate_per_kg": flt(s.rate_per_kg),
				"notes": s.notes,
			}
			for s in doc.scrap_lines
		],
		"additional_charges": [
			{
				"description": c.description,
				"basis": c.basis,
				"rate": flt(c.rate),
				"amount_per_kg": flt(c.amount_per_kg),
			}
			for c in doc.additional_charges
		],
		"processing": _row(
			doc.processing_lines[0] if doc.processing_lines else None,
			(
				"processing_charge_ref",
				"fetched_charge_per_kg",
				"working_charge_per_kg",
				"fetched_freight_per_unit",
				"working_freight_per_unit",
				"fetched_includes_outward_freight",
				"working_includes_outward_freight",
				"override_reason",
			),
		),
		"packaging_lines": [
			_row(
				p,
				(
					"name",
					"packaging_material",
					"fill_quantity_kg",
					"packaging_rate_ref",
					"fetched_rate_per_unit",
					"working_rate_per_unit",
					"packaging_cost_per_kg",
					"rate_freshness",
					"override_reason",
				),
			)
			for p in doc.packaging_lines
		],
		"delivery_lines": [
			_row(
				d,
				(
					"name",
					"source_city",
					"destination_city",
					"destination_country",
					"transport_mode",
					"incoterms",
					"freight_rate_ref",
					"fetched_freight_per_kg",
					"working_freight_per_kg",
					"rate_freshness",
					"override_reason",
				),
			)
			for d in doc.delivery_lines
		],
		"params": {
			"credit_days": cint(doc.credit_days),
			"credit_days_from_customer_product": bool(doc.customer_product_ref),
			"customer_credit_rate_pct": flt(doc.customer_credit_rate_pct),
			"fetched_customer_credit_rate_pct": flt(doc.fetched_customer_credit_rate_pct),
			# Effective margin: the costing's own, else the customer product's (older costings).
			"margin_type": doc.get("margin_type") or (cp or {}).get("margin_type") or "",
			"margin_rate": flt(doc.get("margin_rate"))
			if doc.get("margin_type")
			else flt((cp or {}).get("margin_rate")),
			"margin_from_customer_product": bool(cp and not doc.get("margin_type")),
			"solids_content_pct": flt(doc.solids_content_pct),
			"preferred_bom": doc.preferred_bom,
		},
		"previous": previous,
		"pending_rates": pending_rates,
		"processors": frappe.get_all("Processor", fields=["name", "city"], order_by="name asc"),
		"perms": _perms(doc),
	}


def _combo_view(c):
	return {
		**{k: v for k, v in c.items() if k != "material_lines"},
		"heads": _heads(c),
		"materials": _merge_materials(c.get("material_lines") or []),
	}


def _merge_materials(lines):
	"""One row per material: an RM on several BOM lines is one cost to the user."""
	out = {}
	for m in lines:
		key = (m.get("item"), cint(m.get("is_scrap")))
		row = out.get(key)
		if not row:
			out[key] = {
				"item": m.get("item"),
				"label": m.get("custom_item_label") or m.get("item_name") or m.get("item"),
				"uom": m.get("uom"),
				"qty_per_kg": flt(m.get("qty_per_kg_output")),
				"rate": flt(m.get("working_rate")),
				"amount": flt(m.get("amount_per_kg")),
				"is_scrap": cint(m.get("is_scrap")),
				"freshness": m.get("rate_freshness"),
			}
		else:
			row["qty_per_kg"] += flt(m.get("qty_per_kg_output"))
			row["amount"] += flt(m.get("amount_per_kg"))
	return list(out.values())


def _previous(prev_name, selected):
	if not prev_name or not frappe.db.exists(PC, prev_name):
		return None
	prev = frappe.db.get_value(
		PC,
		prev_name,
		[
			"name",
			"pricing_request",
			"mode",
			"confirmed_selling_price_per_kg",
			"selected_combination",
			"creation",
			"costing_raw",
		],
		as_dict=True,
	)
	if not frappe.has_permission(PC, "read", prev_name):
		return None
	raw = frappe.parse_json(prev.pop("costing_raw") or "{}") or {}
	combos = raw.get("combinations") or []
	# Compare like with like: the same formulation if the previous costing had it.
	same = next((c for c in combos if selected and c.get("bom") == selected.get("bom")), None)
	combo = same or find_selected_combo(combos, prev.selected_combination)
	prices = {}
	if combo:
		prices = {m.get("item"): flt(m.get("working_rate")) for m in combo.get("material_lines") or []}
	return {
		**prev,
		"creation": str(prev.creation),
		"selling_price": flt(prev.confirmed_selling_price_per_kg),
		"compared_bom": combo.get("bom") if combo else None,
		"heads": _heads(combo),
		"rates": prices,
	}


def _row(row, fields):
	if not row:
		return None
	return {f: row.get(f) for f in fields}


def _perms(doc=None):
	roles = set(frappe.get_roles())
	return {
		"can_write": bool(doc.has_permission("write")) if doc else bool(frappe.has_permission(PC, "write")),
		"can_create": bool(frappe.has_permission(PR, "create")),
		"can_approve": bool(roles & APPROVER_ROLES),
		"can_submit_rates": bool(frappe.has_permission("Material Rate", "submit")),
		"can_add_rates": bool(frappe.has_permission("Material Rate", "create")),
		"can_submit_freight": bool(frappe.has_permission("Freight Rate", "submit")),
		"can_add_freight": bool(frappe.has_permission("Freight Rate", "create")),
	}


def _attach_request_info(rows):
	prs = [r.get("pricing_request") for r in rows if r.get("pricing_request")]
	info = {}
	if prs:
		for p in frappe.get_all(
			PR,
			filters={"name": ["in", prs]},
			fields=["name", "status", "quantity_kg", "priority"],
		):
			info[p.name] = p
	for r in rows:
		p = info.get(r.get("pricing_request")) or {}
		r["request_status"] = p.get("status")
		r["quantity_kg"] = p.get("quantity_kg")
		r["priority"] = p.get("priority")


def _attach_labels(rows):
	cps = {r.customer_product_ref for r in rows if r.get("customer_product_ref")}
	labels = {}
	if cps:
		labels = dict(
			frappe.get_all(
				"Customer Product",
				filters={"name": ["in", list(cps)]},
				fields=["name", "customer_product_label"],
				as_list=True,
			)
		)
	names = {}
	custs = {r.customer for r in rows if r.get("customer")}
	if custs:
		names = dict(
			frappe.get_all(
				"Customer",
				filters={"name": ["in", list(custs)]},
				fields=["name", "customer_name"],
				as_list=True,
			)
		)
	for r in rows:
		r["title"] = (
			labels.get(r.get("customer_product_ref"))
			or r.get("item_name")
			or r.get("customer_product_code")
			or r.get("item")
		)
		r["customer_name"] = names.get(r.get("customer"))


# ── Raw materials ────────────────────────────────────────────────────────────


@frappe.whitelist()
def get_rm_list():
	_check_workbench_access()
	frappe.has_permission(PC, "read", throw=True)
	items = rm_insights.bom_raw_materials()
	summary = rm_insights.rm_summary(items)
	bom = frappe.qb.DocType("BOM")
	bi = frappe.qb.DocType("BOM Item")
	counts = dict(
		frappe.qb.from_(bi)
		.join(bom)
		.on(bom.name == bi.parent)
		.where((bom.docstatus == 1) & (bom.is_active == 1))
		.select(bi.item_code, Count(bi.parent).distinct())
		.groupby(bi.item_code)
		.run()
	)
	rows = []
	for item, s in summary.items():
		rows.append({**s, "formulations": counts.get(item, 0)})
	rows.sort(key=lambda r: r["label"].lower())
	return rows


@frappe.whitelist()
def get_rm_detail(item: str, city: str | None = None, from_date: str | None = None):
	_check_workbench_access()
	frappe.has_permission(PC, "read", throw=True)
	return rm_insights.rm_detail(item, city=city or None, from_date=from_date or None)


@frappe.whitelist(methods=["POST"])
def add_material_rate(data, submit: int = 0):
	"""Records a supplier rate from the workbench. Fills the costing's pending request if there is one."""
	_check_workbench_access()
	data = frappe.parse_json(data)
	item, city = data.get("item"), data.get("city") or None
	if not item:
		frappe.throw(_("Item is required."))
	pending_filters = {"item": item, "docstatus": 0, "requested_on": ["is", "set"]}
	if city:
		pending_filters["city"] = city
	pending = frappe.db.get_value("Material Rate", pending_filters, "name")
	mr = frappe.get_doc("Material Rate", pending) if pending else frappe.new_doc("Material Rate")
	mr.update(
		{
			"item": item,
			"city": city,
			"supplier": data.get("supplier"),
			"rate_type": "All-In Delivered",
			"delivered_rate": flt(data.get("rate")),
			"uom": frappe.db.get_value("Item", item, "stock_uom") or "Kg",
			"credit_days": cint(data.get("credit_days")),
			"lead_time_days": cint(data.get("lead_time_days")) or None,
			"valid_from": data.get("valid_from") or today(),
			"valid_to": data.get("valid_to") or None,
			"notes": data.get("notes"),
		}
	)
	mr.save()
	if cint(submit):
		mr.submit()
	return {"name": mr.name, "docstatus": mr.docstatus}


@frappe.whitelist(methods=["POST"])
def add_freight_rate(name: str, row: str, data, submit: int = 0):
	"""Records the freight for one delivery line of costing `name`, filling its pending request."""
	_check_workbench_access()
	data = frappe.parse_json(data)
	doc = frappe.get_doc(PC, name)
	doc.check_permission("read")
	line = next((d for d in doc.delivery_lines if d.name == row), None)
	if not line:
		frappe.throw(_("Delivery line not found."))
	if not (line.source_address and line.destination_address):
		frappe.throw(_("The processor or customer has no address, so this route has no freight rate."))
	route = {
		"source_address": line.source_address,
		"destination_address": line.destination_address,
		"transport_mode": line.transport_mode or "Barrels",
		"docstatus": 0,
	}
	pending = frappe.db.get_value("Freight Rate", {**route, "requested_on": ["is", "set"]}, "name")
	fr = frappe.get_doc("Freight Rate", pending) if pending else frappe.new_doc("Freight Rate")
	fr.update(
		{
			**{k: v for k, v in route.items() if k != "docstatus"},
			"source_city": line.source_city,
			"destination_city": line.destination_city,
			"destination_country": line.destination_country,
			"incoterms": line.incoterms,
			"is_export": line.is_export,
			"freight_per_kg": flt(data.get("freight_per_kg")),
			"currency": data.get("currency") or None,
			"forex_rate": flt(data.get("forex_rate")) or None,
			"valid_from": data.get("valid_from") or today(),
			"valid_to": data.get("valid_to") or None,
			"notes": data.get("notes"),
		}
	)
	fr.save()
	if cint(submit):
		fr.submit()
	return {"name": fr.name, "docstatus": fr.docstatus}


# ── RMC price list ───────────────────────────────────────────────────────────


@frappe.whitelist()
def get_rmc(name: str | None = None):
	"""One month's RMC price list, with the months there are to choose from."""
	_check_workbench_access()
	frappe.has_permission("RMC Price List", "read", throw=True)
	months = frappe.get_all("RMC Price List", fields=["name", "month"], order_by="month desc")
	if not months:
		return {"months": [], "list": None}
	doc = frappe.get_doc("RMC Price List", name or months[0].name)
	rows = []
	for r in doc.items:
		row = r.as_dict(no_default_fields=True)
		row["breakdown"] = frappe.parse_json(r.breakdown or "[]")
		rows.append(row)
	return {
		"months": [{"name": m.name, "month": str(m.month)} for m in months],
		"list": {
			"name": doc.name,
			"month": str(doc.month),
			"generated_on": str(doc.generated_on) if doc.generated_on else None,
			"products": doc.products,
			"complete": doc.complete,
			"notes": doc.notes,
			"rows": rows,
		},
	}


@frappe.whitelist(methods=["POST"])
def generate_rmc():
	"""Re-prices this month's list at today's rates."""
	_check_workbench_access()
	frappe.has_permission("RMC Price List", "create", throw=True)
	from mpd_customizations.costing.services.rmc_price_list import build

	return get_rmc(build())
