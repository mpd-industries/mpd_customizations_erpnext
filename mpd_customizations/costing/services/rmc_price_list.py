"""The monthly RMC price list: raw material cost of every product at the latest rates.

Each raw material is priced at its most recent price, whatever the source: the latest of its
newest Material Rate (by valid-from date), its last Purchase Order and its last Purchase Invoice,
all at 60-day credit. On the same day a quote beats an order, and an order beats an invoice.
If it has none of these and is an intermediate with its own active BOM, that BOM's RMC is used;
otherwise it is missing, the product's RMC is understated, and the row says which RMs had no price.

RMC per unit of product = Σ(stock qty per unit × rate) × (1 + process loss %). Scrap credits
are not taken off: scrap rates are entered per costing, not kept as master data.

One list per month (`RMC-YYYY-MM`), built on the 1st by the scheduler or on demand. The default
BOM's RMC also goes to the "RMC" price list as an Item Price per product.
"""

from collections import defaultdict

import frappe
from frappe.utils import flt, get_first_day, getdate, now_datetime, today

from mpd_customizations.costing.services import rm_insights
from mpd_customizations.costing.services.config import get_config
from mpd_customizations.costing.services.cost_calculator import compute_equalized_rate

PRICE_LIST = "RMC"
SOURCE_LABELS = {
	"material_rate": "Material Rate",
	"purchase": "Last purchase",
	"purchase_order": "Purchase Order",
	"expired": "Expired Material Rate",
	"alternative": "Item Alternative",
	"formulation": "Own formulation",
	"missing": "Missing",
}


def generate_for_current_month():
	"""Monthly scheduler entry point."""
	build(today())


def build(month=None) -> str:
	"""Builds (or rebuilds) the list for `month` and returns its name."""
	month = get_first_day(month or today())
	name = f"RMC-{getdate(month):%Y-%m}"
	rows = compute()
	_attach_previous(rows, month)

	doc = frappe.get_doc("RMC Price List", name) if frappe.db.exists("RMC Price List", name) else None
	if not doc:
		doc = frappe.new_doc("RMC Price List")
		doc.month = month
	doc.generated_on = now_datetime()
	doc.products = len({r["item"] for r in rows})
	doc.complete = len({r["item"] for r in rows if r["is_default"] and not r["rates_missing"]})
	doc.notes = (
		"Each raw material at its most recent price: the latest of its newest Material Rate, last purchase "
		"order and last purchase invoice (all at 60-day credit), else its own formulation's RMC. "
		"Includes process loss; scrap credits are not deducted."
	)
	doc.set("items", [])
	for r in rows:
		doc.append("items", r)
	doc.save(ignore_permissions=True)
	_update_price_list(rows, month)
	return doc.name


def compute() -> list[dict]:
	"""One row per active BOM, the default one of each product first."""
	boms = frappe.get_all(
		"BOM",
		filters={"docstatus": 1, "is_active": 1},
		fields=[
			"name",
			"item",
			"is_default",
			"quantity",
			"process_loss_percentage",
			"custom_formulation_id",
		],
		order_by="item asc, is_default desc, name asc",
	)
	lines = defaultdict(list)
	for bi in frappe.get_all(
		"BOM Item",
		filters={"parenttype": "BOM", "parent": ["in", [b.name for b in boms]]},
		fields=["parent", "item_code", "stock_qty"],
	):
		lines[bi.parent].append(bi)

	rm_items = sorted({bi.item_code for rows in lines.values() for bi in rows})
	alts = rm_insights.alternatives(rm_items)
	summary = rm_insights.rm_summary(sorted(set(rm_items) | {a for v in alts.values() for a in v}))
	products = rm_insights.item_info(list({b.item for b in boms}))
	default_bom = {b.item: b.name for b in boms if b.is_default}
	for b in boms:
		default_bom.setdefault(b.item, b.name)
	bom_by_name = {b.name: b for b in boms}

	memo = {}
	config = get_config()

	def equalised(doc):
		"""An order or invoice price at 60-day credit, like a Material Rate's."""
		return compute_equalized_rate(
			flt(doc["rate"]),
			doc.get("credit_days") or 0,
			config.supplier_financing_rate_pct,
			config.credit_benefit_rate_pct,
		)

	def bom_cost(bom_name, trail=()):
		"""(rmc per unit, gross, breakdown) of one BOM; intermediates priced through their own BOM."""
		if bom_name in memo:
			return memo[bom_name]
		bom = bom_by_name[bom_name]
		per = flt(bom.quantity) or 1.0
		gross = 0.0
		breakdown = []
		for bi in lines.get(bom_name, []):
			rate, source, ref = rate_for(bi.item_code, trail + (bom.item,))
			qty = flt(bi.stock_qty) / per
			gross += qty * rate
			breakdown.append(
				{
					"item": bi.item_code,
					"label": (summary.get(bi.item_code) or {}).get("label", bi.item_code),
					"qty": qty,
					"rate": rate,
					"amount": qty * rate,
					"source": source,
					"ref": ref,
				}
			)
		loss = max(flt(bom.process_loss_percentage), 0.0)
		result = (gross * (1 + loss / 100), gross, breakdown)
		memo[bom_name] = result
		return result

	def rate_for(item, trail):
		own = newest(item)
		if own:
			return own[:3]
		# No price of its own: the newest price among its Item Alternatives.
		found = [p for a in alts.get(item, []) if (p := newest(a))]
		if found:
			rate, _source, ref, day = max(found, key=lambda p: p[3])
			return rate, "alternative", ref
		bom = default_bom.get(item)
		if bom and item not in trail:
			return bom_cost(bom, trail)[0], "formulation", bom
		return 0.0, "missing", None

	def newest(item):
		"""(rate, source, ref, date) of the item's most recent price, or None."""
		s = summary.get(item) or {}
		# The most recent price wins, whatever its source. Same day: quote, then order, then invoice.
		candidates = []
		mr = s.get("latest_material_rate")
		if mr:
			source = "material_rate" if mr["freshness"] == "Current" else "expired"
			rate = flt(mr["rate_60d_equivalent"] or mr["delivered_rate"])
			candidates.append((getdate(mr["valid_from"]), 0, rate, source, mr["name"]))
		lo = s.get("last_order")
		if lo:
			candidates.append((getdate(lo["date"]), 1, equalised(lo), "purchase_order", lo["order"]))
		lp = s.get("last_purchase")
		if lp:
			candidates.append((getdate(lp["date"]), 2, equalised(lp), "purchase", lp["invoice"]))
		if candidates:
			day, _rank, rate, source, ref = max(candidates, key=lambda c: (c[0], -c[1]))
			return rate, source, ref, day
		return None

	rows = []
	for b in boms:
		rmc, gross, breakdown = bom_cost(b.name)
		counts = defaultdict(int)
		for line in breakdown:
			counts[line["source"]] += 1
		info = products.get(b.item, {})
		warning = _mass_balance_warning(b, lines.get(b.name, []), info.get("stock_uom"))
		rows.append(
			{
				"item": b.item,
				"item_label": info.get("label", b.item),
				"item_group": info.get("item_group"),
				"bom": b.name,
				"formulation_id": b.custom_formulation_id or b.name,
				"is_default": int(default_bom.get(b.item) == b.name),
				"uom": info.get("stock_uom"),
				"rmc_per_unit": rmc,
				"gross_rm_per_unit": gross,
				"process_loss_pct": flt(b.process_loss_percentage),
				"rates_material_rate": counts["material_rate"],
				"rates_purchase": counts["purchase"],
				"rates_purchase_order": counts["purchase_order"],
				"rates_expired": counts["expired"],
				"rates_alternative": counts["alternative"],
				"rates_formulation": counts["formulation"],
				"rates_missing": counts["missing"],
				"missing_items": ", ".join(
					line["label"] for line in breakdown if line["source"] == "missing"
				),
				"breakdown": frappe.as_json(breakdown, indent=None),
				"warning": warning,
			}
		)
	# Default BOM first within each product, products by name.
	rows.sort(key=lambda r: (r["item_label"].lower(), -r["is_default"], r["formulation_id"]))
	return rows


def _mass_balance_warning(bom, bom_lines, uom):
	"""A BOM making kg from kg should use roughly its own weight in inputs.

	A formulation typed in as percentages under a BOM quantity of 1 uses ~100× and prices ~100× too high.
	"""
	if (uom or "").lower() not in ("kg", "kgs"):
		return ""
	inputs = sum(flt(bi.stock_qty) for bi in bom_lines)
	out = flt(bom.quantity) or 1.0
	ratio = inputs / out
	# Condensation resins lose water, so up to ~5x inputs can be real; beyond that it is data entry.
	if 0.5 <= ratio <= 5:
		return ""
	return (
		f"Inputs weigh {ratio:.1f}× the BOM quantity ({inputs:g} kg in for {out:g} kg out). "
		"Check the BOM quantity."
	)


def _attach_previous(rows, month):
	prev_name = frappe.db.get_value("RMC Price List", {"month": ["<", month]}, "name", order_by="month desc")
	if not prev_name:
		return
	prev = {
		r.bom: flt(r.rmc_per_unit)
		for r in frappe.get_all(
			"RMC Price List Item",
			filters={"parent": prev_name, "parenttype": "RMC Price List"},
			fields=["bom", "rmc_per_unit"],
		)
	}
	for r in rows:
		before = prev.get(r["bom"])
		if before:
			r["prev_rmc_per_unit"] = before
			r["change_pct"] = (r["rmc_per_unit"] - before) / before * 100


def _update_price_list(rows, month):
	"""Keeps one Item Price per product on the RMC price list, at its default BOM's RMC."""
	if not frappe.db.exists("Price List", PRICE_LIST):
		frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": PRICE_LIST,
				"currency": frappe.db.get_default("currency") or "INR",
				"buying": 1,
				"selling": 0,
				"enabled": 1,
			}
		).insert(ignore_permissions=True)

	existing = {
		(p.item_code, p.uom): p.name
		for p in frappe.get_all(
			"Item Price", filters={"price_list": PRICE_LIST}, fields=["name", "item_code", "uom"]
		)
	}
	for r in rows:
		# A formulation flagged as doubtful stays off the price list until its BOM is fixed.
		if not r["is_default"] or not r["rmc_per_unit"] or r.get("warning"):
			continue
		values = {
			"price_list_rate": round(r["rmc_per_unit"], 2),
			"valid_from": month,
			"note": f"RMC {getdate(month):%b %Y} from {r['bom']}"
			+ (f"; {r['rates_missing']} raw material(s) without a rate" if r["rates_missing"] else ""),
		}
		name = existing.get((r["item"], r["uom"]))
		if name:
			frappe.db.set_value("Item Price", name, values)
		else:
			frappe.get_doc(
				{
					"doctype": "Item Price",
					"item_code": r["item"],
					"price_list": PRICE_LIST,
					"uom": r["uom"],
					**values,
				}
			).insert(ignore_permissions=True)
