import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, today

from mpd_customizations.costing.services.cost_calculator import compute_additional_charge_amount
from mpd_customizations.costing.services.costing_engine import build_cost_summary, find_selected_combo


class PricingCalculation(Document):
	def before_cancel(self):
		# Frappe reads this from the instance: a costing and its request cancel together.
		self.ignore_linked_doctypes = ["Pricing Request", "Material Rate", "Freight Rate"]

	def before_insert(self):
		if not self.valid_until:
			self.valid_until = add_days(today(), 7)

	def validate(self):
		if self.solids_content_pct is not None:
			if not (0 < self.solids_content_pct < 100):
				frappe.throw(_("Solids Content % must be between 0 and 100 (exclusive)."))

		if self.customer_product_ref:
			cp_status = frappe.db.get_value("Customer Product", self.customer_product_ref, "status")
			if cp_status != "Approved":
				frappe.throw(_("Customer Product must be Approved before creating a quote."))
			# Customer Quote mode — sync export flag from Customer Product
			cp_is_export = (
				frappe.db.get_value("Customer Product", self.customer_product_ref, "is_export") or 0
			)
			self.is_export = cp_is_export
		elif self.item:
			bom_exists = frappe.db.exists("BOM", {"item": self.item, "is_active": 1, "docstatus": 1})
			if not bom_exists:
				frappe.throw(
					_("Item {0} has no active submitted BOM. Only items with a BOM can be costed.").format(
						self.item
					)
				)

		# Recompute packaging line derived fields
		for pl in self.packaging_lines or []:
			fill = pl.fill_quantity_kg or 0
			if fill:
				pl.packages_per_kg = 1.0 / fill
				if pl.working_rate_per_unit is not None:
					pl.working_rate_per_kg = (pl.working_rate_per_unit or 0) / fill
				pl.packaging_cost_per_kg = pl.working_rate_per_kg or 0
			else:
				pl.packages_per_kg = 0
				pl.packaging_cost_per_kg = 0

		# Recompute delivery line derived fields
		for dl in self.delivery_lines or []:
			dl.delivery_cost_per_kg_inr = dl.working_freight_per_kg or 0

		solids = self.solids_content_pct or 0
		for charge in self.additional_charges or []:
			charge.amount_per_kg = compute_additional_charge_amount(charge.rate or 0, charge.basis, solids)

	def before_submit(self):
		if self.mode != "Approved":
			frappe.throw(_("Cannot submit — Pricing Calculation must be in Approved mode first."))

	def on_submit(self):
		if not self.pricing_request:
			return
		raw = frappe.parse_json(self.costing_raw) if self.costing_raw else {}
		combinations = raw.get("combinations") or []
		combo = find_selected_combo(combinations, self.selected_combination)
		if not combo:
			return
		summary = build_cost_summary(combo, raw)
		# JSON must be serialized before set_value — labels contain "%" (e.g. credit rate)
		frappe.db.set_value(
			"Pricing Request",
			self.pricing_request,
			"cost_summary_json",
			frappe.as_json(summary),
			update_modified=False,
		)

	def on_trash(self):
		"""A draft costing can always be deleted: drop its pending rate requests and every link to it."""
		if self.pricing_request:
			frappe.db.set_value("Pricing Request", self.pricing_request, "pricing_calculation", "")
		# Costings that were started from this one keep their data, only the reference goes.
		frappe.db.set_value(
			"Pricing Request", {"previous_pricing_ref": self.name}, "previous_pricing_ref", None
		)
		for doctype in ("Material Rate", "Freight Rate"):
			# Pending requests this costing raised go; submitted rates stay, unlinked.
			frappe.db.delete(doctype, {"pricing_calculation": self.name, "docstatus": 0})
			frappe.db.set_value(doctype, {"pricing_calculation": self.name}, "pricing_calculation", None)

	def get_print_context(self) -> dict:
		"""What the Costing Sheet print format shows: the chosen formulation, its build-up and materials."""
		from mpd_customizations.costing.api.workbench import _combo_view

		raw = frappe.parse_json(self.costing_raw or "{}") or {}
		combo = find_selected_combo(raw.get("combinations") or [], self.selected_combination)
		if not combo:
			return {"combo": None}
		view = _combo_view(combo)
		rate_lines = {rl.item: rl for rl in self.rate_lines}
		materials = sorted(
			(m for m in view["materials"] if not m["is_scrap"]), key=lambda m: m["amount"], reverse=True
		)
		for m in materials:
			rl = rate_lines.get(m["item"])
			m["source"] = (
				f"{rl.rate_source_type or 'Material Rate'} {rl.rate_source_ref}"
				if rl and rl.rate_source_ref
				else ("Entered by hand" if m["rate"] else "No price")
			)
			m["supplier"] = rl.supplier if rl else ""
		request = (
			frappe.db.get_value(
				"Pricing Request", self.pricing_request, ["quantity_kg", "priority", "notes"], as_dict=True
			)
			if self.pricing_request
			else None
		) or {}
		return {
			"combo": view,
			"heads": [h for h in view["heads"] if h["amount"]],
			"materials": materials,
			"scrap": [m for m in view["materials"] if m["is_scrap"]],
			"request": request,
			# Older costings predate some keys: read them here, with fallbacks, not in the template.
			"gross_rm": view.get("gross_rm_cost_per_kg", view.get("rm_cost_per_kg")) or 0,
			"formulation": view.get("formulation_id") or view.get("bom"),
			"formulation_description": view.get("formulation_description") or "",
			"selling_price": view.get("selling_price_per_kg") or 0,
			"title": frappe.db.get_value(
				"Customer Product", self.customer_product_ref, "customer_product_label"
			)
			if self.customer_product_ref
			else (self.item_name or self.item),
		}
