import frappe
from frappe import _
from frappe.model.document import Document


class PricingRequest(Document):
	def before_cancel(self):
		# Frappe reads this from the instance: a request and its costing cancel together.
		self.ignore_linked_doctypes = ["Pricing Calculation"]

	def after_insert(self):
		pc_name = _create_calculation(self)
		if pc_name:
			_run_initial_evaluation(pc_name)

	def validate(self):
		if not self.product and not self.customer_product:
			frappe.throw(_("Either Product or Customer Product is required."))

		if self.customer_product:
			cp_status = frappe.db.get_value("Customer Product", self.customer_product, "status")
			if cp_status != "Approved":
				frappe.throw(_("Customer Product must be Approved before creating a quote."))

		if self.solids_content_pct is not None:
			if not (0 < self.solids_content_pct < 100):
				frappe.throw(_("Solids Content % must be between 0 and 100 (exclusive)."))

		# Derive city from processor (server-side fallback for fetch_from)
		if self.processor and not self.city:
			self.city = frappe.db.get_value("Processor", self.processor, "city") or ""

		# Auto-fill solids from Customer Product's first formulation if not set
		if self.customer_product and not self.solids_content_pct:
			formulation = frappe.get_all(
				"Customer Product Formulation",
				filters={"parent": self.customer_product},
				fields=["bom"],
				limit=1,
			)
			if formulation and formulation[0].bom:
				item = frappe.db.get_value("BOM", formulation[0].bom, "item")
				if item:
					solids = frappe.db.get_value("Item", item, "custom_solids_content_pct")
					if solids:
						self.solids_content_pct = solids

		if self.quantity_kg and self.confirmed_price_per_kg:
			self.total_price = self.quantity_kg * self.confirmed_price_per_kg
		else:
			self.total_price = 0

	def before_submit(self):
		if self.status != "Ready to Quote":
			frappe.throw(
				_("Cannot submit — status must be 'Ready to Quote'. Current status: {0}").format(self.status)
			)
		self.status = "Pending Approval"

	def on_trash(self):
		"""Deleting a draft request deletes its draft costing with it."""
		calc = self.pricing_calculation or frappe.db.get_value(
			"Pricing Calculation", {"pricing_request": self.name}, "name"
		)
		if calc and frappe.db.exists("Pricing Calculation", calc):
			if frappe.db.get_value("Pricing Calculation", calc, "docstatus") == 1:
				frappe.throw(
					_("Costing {0} is approved. Cancel it before deleting this request.").format(calc)
				)
			frappe.delete_doc("Pricing Calculation", calc, ignore_permissions=True)
		for doctype in ("Material Rate", "Freight Rate"):
			frappe.db.delete(doctype, {"pricing_request": self.name, "docstatus": 0})
			frappe.db.set_value(doctype, {"pricing_request": self.name}, "pricing_request", None)

	def on_cancel(self):
		# Cancelled with its costing it is void; cancelled on its own it goes back to Draft.
		calc_cancelled = (
			self.pricing_calculation
			and frappe.db.get_value("Pricing Calculation", self.pricing_calculation, "docstatus") == 2
		)
		frappe.db.set_value(
			"Pricing Request", self.name, "status", "Cancelled" if calc_cancelled else "Draft"
		)


def _run_initial_evaluation(pc_name):
	from mpd_customizations.costing.services.config import get_config
	from mpd_customizations.costing.services.costing_engine import CostingEngine
	from mpd_customizations.costing.services.rate_source_registry import get_default_registry

	try:
		CostingEngine(get_default_registry(), get_config()).evaluate(pc_name, "auto")
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Initial evaluation failed for {pc_name}")


def _create_calculation(pr):
	"""Creates the request's Pricing Calculation, reusing a previous costing when there is one.

	`pr.flags.copy_from` names the costing to start from (the workbench passes the one the user
	picked); `pr.flags.start_fresh` skips reuse. Without either, the last approved costing for the
	same product is reused, as before.
	"""
	pc_data = {
		"doctype": "Pricing Calculation",
		"pricing_request": pr.name,
		"city": pr.city,
		"processor": pr.processor or "",
		"processor_name": frappe.db.get_value("Processor", pr.processor, "processor_name")
		if pr.processor
		else "",
		"solids_content_pct": pr.solids_content_pct or 0,
		"mode": "Draft",
	}

	if pr.customer_product:
		# Customer Quote mode — populate from Customer Product
		cp = frappe.get_doc("Customer Product", pr.customer_product)
		pc_data["customer_product_ref"] = pr.customer_product
		pc_data["customer"] = cp.customer
		pc_data["customer_product_code"] = cp.customer_product_code
		pc_data["is_export"] = cp.is_export or 0
		pc_data["margin_type"] = cp.margin_type or ""
		pc_data["margin_rate"] = cp.margin_rate or 0
	else:
		cp = None
		pc_data["item"] = pr.product

	pc = frappe.get_doc(pc_data)

	prev_name = _previous_costing_for(pr)
	if prev_name:
		copy_previous_costing(pc, prev_name)
		update = {"previous_pricing_ref": prev_name}
		if not pr.processor and pc.processor:
			# No processor given: the one from the costing reused.
			update.update({"processor": pc.processor, "city": pc.city})
		frappe.db.set_value("Pricing Request", pr.name, update)
	elif cp and cp.packaging_material:
		# Pre-populate packaging line from Customer Product default
		pc.append(
			"packaging_lines",
			{
				"packaging_material": cp.packaging_material,
				"fill_quantity_kg": cp.fill_quantity_kg or 1.0,
			},
		)

	pc.insert(ignore_permissions=True)
	frappe.db.set_value("Pricing Request", pr.name, "pricing_calculation", pc.name)

	return pc.name


def _previous_costing_for(pr):
	if pr.flags.start_fresh:
		return None
	if pr.flags.copy_from:
		if not frappe.db.exists("Pricing Calculation", pr.flags.copy_from):
			frappe.throw(_("Costing {0} to reuse was not found.").format(pr.flags.copy_from))
		return pr.flags.copy_from
	prev = _get_previous_approved(pr.product or None, pr.customer_product or None, pr.processor or None)
	return prev["name"] if prev else None


# Child rows carried over when a costing is reused. Rate lines copy only overridden rows: the
# fetcher keeps a working rate that differs from the fetched one and refreshes all others.
_COPY_TABLES = {
	"additional_charges": ("description", "basis", "rate"),
	"scrap_lines": ("item", "item_name", "uom", "rate_per_kg", "notes"),
	"processing_lines": (
		"processor",
		"processing_charge_ref",
		"fetched_charge_per_kg",
		"fetched_freight_per_unit",
		"fetched_includes_outward_freight",
		"working_charge_per_kg",
		"working_freight_per_unit",
		"working_includes_outward_freight",
		"override_reason",
	),
	"packaging_lines": (
		"packaging_material",
		"fill_quantity_kg",
		"packaging_rate_ref",
		"fetched_rate_per_unit",
		"fetched_rate_per_kg",
		"working_rate_per_unit",
		"working_rate_per_kg",
		"override_reason",
	),
	"delivery_lines": (
		"source_address",
		"source_city",
		"destination_address",
		"destination_country",
		"destination_city",
		"is_export",
		"transport_mode",
		"incoterms",
		"freight_rate_ref",
		"fetched_freight_per_kg",
		"fetched_forex_rate",
		"fetched_currency",
		"working_freight_per_kg",
		"working_forex_rate",
		"working_currency",
		"override_reason",
	),
}
_RATE_LINE_FIELDS = (
	"item",
	"item_name",
	"custom_item_label",
	"uom",
	"city",
	"supplier",
	"rate_source_ref",
	"fetched_rate",
	"fetched_supplier_credit_days",
	"working_rate",
	"working_supplier_credit_days",
	"override_reason",
)
_COPY_FIELDS = (
	"preferred_bom",
	"customer_credit_rate_pct",
	"margin_type",
	"margin_rate",
)


def copy_previous_costing(pc, prev_name):
	"""Starts `pc` (unsaved) from costing `prev_name`: parameters, overrides, charges, scrap rates."""
	prev = frappe.get_doc("Pricing Calculation", prev_name)

	if not pc.processor and prev.processor:
		pc.processor = prev.processor
		pc.processor_name = prev.processor_name
		pc.city = prev.city

	for field in _COPY_FIELDS:
		if prev.get(field):
			pc.set(field, prev.get(field))
	if not pc.customer_product_ref:
		pc.credit_days = prev.credit_days or 0
	if prev.selected_combination:
		pc.preferred_bom = prev.selected_combination

	# A different processor or city means different processing and freight: don't carry those.
	same_site = (prev.processor or "") == (pc.processor or "") and (prev.city or "") == (pc.city or "")

	for table, fields in _COPY_TABLES.items():
		if table in ("processing_lines", "delivery_lines") and not same_site:
			continue
		pc.set(table, [])
		for row in prev.get(table) or []:
			pc.append(table, {f: row.get(f) for f in fields})

	pc.set("rate_lines", [])
	for row in prev.rate_lines or []:
		overridden = round(row.working_rate or 0, 2) != round(row.fetched_rate or 0, 2)
		if overridden and (row.city or "") == (pc.city or ""):
			pc.append("rate_lines", {f: row.get(f) for f in _RATE_LINE_FIELDS})


def _get_previous_approved(product, customer_product, processor):
	if customer_product:
		filters = {"customer_product_ref": customer_product, "mode": "Approved"}
	elif product:
		filters = (
			{"item": product, "processor": processor, "mode": "Approved"}
			if processor
			else {"item": product, "mode": "Approved"}
		)
	else:
		return None

	results = frappe.get_all(
		"Pricing Calculation",
		filters=filters,
		fields=["name"],
		order_by="modified desc",
		limit=1,
	)
	return results[0] if results else None
