"""Raw material context for costing: rate history, purchase prices, stock and usage.

Every price is per the item's stock UOM, so Material Rates and purchase invoices in other
units plot on one line. Functions take many items at once and run a fixed number of
queries, whatever the item count.
"""

from collections import defaultdict

import frappe
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, add_months, flt, get_first_day, getdate, today

SPARK_MONTHS = 12


def bom_raw_materials() -> list[str]:
	"""Every item used as a raw material in an active, submitted BOM."""
	bom = frappe.qb.DocType("BOM")
	bi = frappe.qb.DocType("BOM Item")
	rows = (
		frappe.qb.from_(bi)
		.join(bom)
		.on(bom.name == bi.parent)
		.where((bom.docstatus == 1) & (bom.is_active == 1))
		.select(bi.item_code)
		.distinct()
		.run(pluck=True)
	)
	return sorted(rows)


def alternatives(items: list[str]) -> dict:
	"""item → its Item Alternatives (a two-way alternative counts in both directions)."""
	out = {i: [] for i in items}
	if not items:
		return out
	for a in frappe.get_all(
		"Item Alternative",
		filters={"item_code": ["in", items]},
		fields=["item_code", "alternative_item_code"],
	):
		out[a.item_code].append(a.alternative_item_code)
	for a in frappe.get_all(
		"Item Alternative",
		filters={"alternative_item_code": ["in", items], "two_way": 1},
		fields=["item_code", "alternative_item_code"],
	):
		out[a.alternative_item_code].append(a.item_code)
	return {k: sorted(set(v) - {k}) for k, v in out.items()}


def item_info(items: list[str]) -> dict:
	if not items:
		return {}
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", items]},
		fields=["name", "item_name", "custom_item_label", "stock_uom", "item_group"],
	)
	return {
		r.name: {
			"item": r.name,
			"label": r.custom_item_label or r.item_name or r.name,
			"item_name": r.item_name,
			"stock_uom": r.stock_uom,
			"item_group": r.item_group,
		}
		for r in rows
	}


def _uom_factors(items: list[str]) -> dict:
	"""(item, uom) → how many stock units one `uom` holds."""
	factors = {}
	for r in frappe.get_all(
		"UOM Conversion Detail",
		filters={"parenttype": "Item", "parent": ["in", items]},
		fields=["parent", "uom", "conversion_factor"],
	):
		factors[(r.parent, r.uom)] = flt(r.conversion_factor) or 1.0
	for r in frappe.get_all("Item", filters={"name": ["in", items]}, fields=["name", "stock_uom"]):
		factors[(r.name, r.stock_uom)] = 1.0
	return factors


def purchase_history(items: list[str], since=None) -> list[dict]:
	"""Submitted, non-return purchase invoice lines, priced per stock UOM, oldest first."""
	if not items:
		return []
	pi = frappe.qb.DocType("Purchase Invoice")
	pii = frappe.qb.DocType("Purchase Invoice Item")
	query = (
		frappe.qb.from_(pii)
		.join(pi)
		.on(pi.name == pii.parent)
		.where(
			(pi.docstatus == 1) & (pi.is_return == 0) & (pii.item_code.isin(items)) & (pii.base_net_rate > 0)
		)
		.select(
			pii.item_code.as_("item"),
			pi.posting_date.as_("date"),
			pi.supplier,
			pi.supplier_name,
			pi.name.as_("invoice"),
			pi.due_date,
			pii.base_net_rate,
			pii.conversion_factor,
			pii.stock_qty,
			pii.warehouse,
		)
		.orderby(pi.posting_date)
	)
	if since:
		query = query.where(pi.posting_date >= getdate(since))
	rows = query.run(as_dict=True)
	for r in rows:
		r["rate"] = flt(r.pop("base_net_rate")) / (flt(r.pop("conversion_factor")) or 1.0)
		r["qty"] = flt(r.pop("stock_qty"))
		due = r.pop("due_date")
		r["credit_days"] = max((getdate(due) - getdate(r["date"])).days, 0) if due else 0
	return rows


def purchase_order_history(items: list[str], since=None) -> list[dict]:
	"""Submitted purchase order lines, priced per stock UOM, oldest first.

	`credit_days` is the PO's last payment due date less its order date: what the supplier gave.
	"""
	if not items:
		return []
	po = frappe.qb.DocType("Purchase Order")
	poi = frappe.qb.DocType("Purchase Order Item")
	query = (
		frappe.qb.from_(poi)
		.join(po)
		.on(po.name == poi.parent)
		.where((po.docstatus == 1) & (poi.item_code.isin(items)) & (poi.base_net_rate > 0))
		.select(
			poi.item_code.as_("item"),
			po.transaction_date.as_("date"),
			po.supplier,
			po.supplier_name,
			po.name.as_("order"),
			poi.base_net_rate,
			poi.conversion_factor,
			poi.stock_qty,
		)
		.orderby(po.transaction_date)
	)
	if since:
		query = query.where(po.transaction_date >= getdate(since))
	rows = query.run(as_dict=True)
	due = {}
	if rows:
		for d in frappe.get_all(
			"Payment Schedule",
			filters={"parenttype": "Purchase Order", "parent": ["in", list({r.order for r in rows})]},
			fields=["parent", "due_date"],
		):
			if d.due_date and (d.parent not in due or d.due_date > due[d.parent]):
				due[d.parent] = d.due_date
	for r in rows:
		r["rate"] = flt(r.pop("base_net_rate")) / (flt(r.pop("conversion_factor")) or 1.0)
		r["qty"] = flt(r.pop("stock_qty"))
		last_due = due.get(r["order"])
		r["credit_days"] = max((getdate(last_due) - getdate(r["date"])).days, 0) if last_due else 0
	return rows


def material_rate_history(items: list[str], city=None, since=None) -> list[dict]:
	"""Submitted Material Rates, priced per stock UOM, oldest first."""
	if not items:
		return []
	filters = {"docstatus": 1, "item": ["in", items]}
	rows = frappe.get_all(
		"Material Rate",
		filters=filters,
		fields=[
			"name",
			"item",
			"supplier",
			"city",
			"uom",
			"delivered_rate",
			"rate_60d_equivalent",
			"credit_days",
			"valid_from",
			"valid_to",
		],
		order_by="valid_from asc",
	)
	if city:
		# A rate without a city holds in every city.
		rows = [r for r in rows if not r.city or r.city == city]
	if since:
		# Keep a rate that started earlier but was still valid in the window.
		start = getdate(since)
		rows = [r for r in rows if not r.valid_to or getdate(r.valid_to) >= start]
	factors = _uom_factors(items)
	for r in rows:
		f = factors.get((r.item, r.uom), 1.0)
		r["delivered_rate"] = flt(r.delivered_rate) / f
		r["rate_60d_equivalent"] = flt(r.rate_60d_equivalent) / f
	return rows


def stock_by_warehouse(items: list[str]) -> dict:
	"""item → {total, projected, warehouses: [{warehouse, actual_qty, reserved_qty, projected_qty, valuation_rate}]}"""
	out = {i: {"total": 0.0, "projected": 0.0, "value": 0.0, "warehouses": []} for i in items}
	if not items:
		return out
	for b in frappe.get_all(
		"Bin",
		filters={"item_code": ["in", items]},
		fields=[
			"item_code",
			"warehouse",
			"actual_qty",
			"reserved_qty",
			"projected_qty",
			"valuation_rate",
			"stock_value",
		],
		order_by="actual_qty desc",
	):
		if not (b.actual_qty or b.projected_qty or b.reserved_qty):
			continue
		row = out[b.item_code]
		row["warehouses"].append(
			{
				"warehouse": b.warehouse,
				"actual_qty": flt(b.actual_qty),
				"reserved_qty": flt(b.reserved_qty),
				"projected_qty": flt(b.projected_qty),
				"valuation_rate": flt(b.valuation_rate),
			}
		)
		row["total"] += flt(b.actual_qty)
		row["projected"] += flt(b.projected_qty)
		row["value"] += flt(b.stock_value)
	return out


def where_used(item: str) -> list[dict]:
	"""Active submitted BOMs that use `item`, with the products and customer products they cost."""
	bom = frappe.qb.DocType("BOM")
	bi = frappe.qb.DocType("BOM Item")
	rows = (
		frappe.qb.from_(bi)
		.join(bom)
		.on(bom.name == bi.parent)
		.where((bom.docstatus == 1) & (bom.is_active == 1) & (bi.item_code == item))
		.select(
			bom.name.as_("bom"),
			bom.item.as_("product"),
			bom.custom_formulation_id.as_("formulation_id"),
			# An RM can sit on several lines of one BOM: one row per BOM.
			(Sum(bi.qty) / bom.quantity).as_("qty_per_kg"),
		)
		.groupby(bom.name)
		.run(as_dict=True)
	)
	if not rows:
		return []
	labels = {k: v["label"] for k, v in item_info([r.product for r in rows]).items()}
	cps = defaultdict(list)
	for f in frappe.get_all(
		"Customer Product Formulation",
		filters={"parenttype": "Customer Product", "bom": ["in", [r.bom for r in rows]]},
		fields=["parent", "bom"],
	):
		cps[f.bom].append(f.parent)
	for r in rows:
		r["product_label"] = labels.get(r.product, r.product)
		r["qty_per_kg"] = flt(r.qty_per_kg)
		r["customer_products"] = cps.get(r.bom, [])
	return rows


def _price_points(purchases: list[dict], rates: list[dict], orders: list[dict] | None = None) -> list[tuple]:
	"""One date-ordered price series: invoice and order prices, and the rate each Material Rate started at."""
	points = [(getdate(p["date"]), p["rate"]) for p in purchases + (orders or [])]
	points += [(getdate(r["valid_from"]), r["delivered_rate"]) for r in rates if r["delivered_rate"]]
	return sorted(points)


def _price_on(points: list[tuple], day):
	price = None
	for d, rate in points:
		if d > day:
			break
		price = rate
	return price


def _change_pct(points: list[tuple], days: int):
	if not points:
		return None
	latest = points[-1][1]
	before = _price_on(points, add_days(points[-1][0], -days))
	if not before:
		return None
	return (latest - before) / before * 100


def _current_rate(rates: list[dict], city=None) -> dict | None:
	"""The cheapest Material Rate valid today, else the latest expired one: the source's rule."""
	day = getdate(today())
	scoped = [r for r in rates if not city or not r["city"] or r["city"] == city]
	current = [
		r
		for r in scoped
		if getdate(r["valid_from"]) <= day and (not r["valid_to"] or getdate(r["valid_to"]) >= day)
	]
	if current:
		best = min(current, key=lambda r: r["rate_60d_equivalent"] or r["delivered_rate"])
		return {**_rate_view(best), "freshness": "Current"}
	if scoped:
		return {**_rate_view(scoped[-1]), "freshness": "Expired"}
	return None


def _latest_rate(rates: list[dict], city=None) -> dict | None:
	"""The Material Rate that started most recently (valid or not), today or before."""
	day = getdate(today())
	scoped = [
		r
		for r in rates
		if (not city or not r["city"] or r["city"] == city) and getdate(r["valid_from"]) <= day
	]
	if not scoped:
		return None
	r = max(scoped, key=lambda r: (getdate(r["valid_from"]), -(r["rate_60d_equivalent"] or 0)))
	expired = r["valid_to"] and getdate(r["valid_to"]) < day
	return {**_rate_view(r), "freshness": "Expired" if expired else "Current"}


def _rate_view(r: dict) -> dict:
	return {
		"name": r["name"],
		"supplier": r["supplier"],
		"city": r["city"],
		"delivered_rate": r["delivered_rate"],
		"rate_60d_equivalent": r["rate_60d_equivalent"],
		"credit_days": r["credit_days"],
		"valid_from": str(r["valid_from"]) if r["valid_from"] else None,
		"valid_to": str(r["valid_to"]) if r["valid_to"] else None,
	}


def _monthly_spark(points: list[tuple]) -> list[float | None]:
	"""Average price per month over the last SPARK_MONTHS months; a gap carries the last price."""
	start = get_first_day(add_months(today(), -(SPARK_MONTHS - 1)))
	buckets = defaultdict(list)
	carry = None
	for d, rate in points:
		if d < start:
			carry = rate
		else:
			buckets[(d.year, d.month)].append(rate)
	spark = []
	for i in range(SPARK_MONTHS):
		m = add_months(start, i)
		vals = buckets.get((m.year, m.month))
		if vals:
			carry = sum(vals) / len(vals)
		spark.append(round(carry, 2) if carry is not None else None)
	return spark


def rm_summary(items: list[str], city=None) -> dict:
	"""item → everything the RM table shows in one row. A fixed number of queries for any item count."""
	items = sorted(set(items))
	if not items:
		return {}
	since = add_months(today(), -24)
	info = item_info(items)
	purchases = defaultdict(list)
	for p in purchase_history(items, since):
		purchases[p["item"]].append(p)
	rates = defaultdict(list)
	for r in material_rate_history(items, since=since):
		rates[r["item"]].append(r)
	orders = defaultdict(list)
	for o in purchase_order_history(items, since):
		orders[o["item"]].append(o)
	stock = stock_by_warehouse(items)
	cutoff_90 = getdate(add_days(today(), -90))

	out = {}
	for item in items:
		ps = purchases.get(item, [])
		rs = rates.get(item, [])
		os_ = orders.get(item, [])
		points = _price_points(ps, [r for r in rs if not city or not r["city"] or r["city"] == city], os_)
		last_order = os_[-1] if os_ else None
		recent = [p for p in ps if getdate(p["date"]) >= cutoff_90]
		recent_qty = sum(p["qty"] for p in recent)
		last = ps[-1] if ps else None
		out[item] = {
			**info.get(item, {"item": item, "label": item, "stock_uom": ""}),
			"material_rate": _current_rate(rs, city),
			"latest_material_rate": _latest_rate(rs, city),
			"last_purchase": {
				"rate": last["rate"],
				"date": str(last["date"]),
				"supplier": last["supplier_name"] or last["supplier"],
				"supplier_id": last["supplier"],
				"invoice": last["invoice"],
				"credit_days": last["credit_days"],
			}
			if last
			else None,
			"last_order": {
				"rate": last_order["rate"],
				"date": str(last_order["date"]),
				"supplier": last_order["supplier_name"] or last_order["supplier"],
				"supplier_id": last_order["supplier"],
				"order": last_order["order"],
				"credit_days": last_order["credit_days"],
			}
			if last_order
			else None,
			# Quantity-weighted, so one small top-up doesn't swing it.
			"avg_purchase_90d": (sum(p["rate"] * p["qty"] for p in recent) / recent_qty)
			if recent_qty
			else None,
			"change_30d_pct": _change_pct(points, 30),
			"change_90d_pct": _change_pct(points, 90),
			"spark": _monthly_spark(points),
			"stock": stock[item]["total"],
			"stock_projected": stock[item]["projected"],
		}
	return out


def rm_detail(item: str, city=None, from_date=None) -> dict:
	"""Everything the RM drawer and the RM page show for one item."""
	since = from_date or add_months(today(), -24)
	purchases = purchase_history([item], since)
	rates = material_rate_history([item], city=city, since=since)
	orders = purchase_order_history([item], since)
	summary = rm_summary([item], city).get(item, {})
	suppliers = defaultdict(lambda: {"qty": 0.0, "value": 0.0, "last_date": None, "invoices": 0})
	for p in purchases:
		s = suppliers[p["supplier_name"] or p["supplier"]]
		s["qty"] += p["qty"]
		s["value"] += p["qty"] * p["rate"]
		s["invoices"] += 1
		s["last_date"] = str(p["date"])
	return {
		"summary": summary,
		"purchases": [{**p, "date": str(p["date"])} for p in purchases],
		"orders": [{**o, "date": str(o["date"])} for o in orders],
		"material_rates": [
			{**_rate_view(r), "valid_from": str(r["valid_from"]), "valid_to": str(r["valid_to"] or "")}
			for r in rates
		],
		"suppliers": sorted(
			(
				{"supplier": k, "avg_rate": v["value"] / v["qty"] if v["qty"] else None, **v}
				for k, v in suppliers.items()
			),
			key=lambda s: s["last_date"] or "",
			reverse=True,
		),
		"stock": stock_by_warehouse([item])[item],
		"where_used": where_used(item),
	}
