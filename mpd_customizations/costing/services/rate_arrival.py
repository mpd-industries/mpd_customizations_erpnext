"""Re-costs open calculations when a rate they were waiting for is submitted."""

import frappe

OPEN_MODES = ("Draft", "Ready for Working", "Ready to Quote")


def on_material_rate_submit(doc, method=None):
	filters = {"parenttype": "Pricing Calculation", "item": doc.item}
	if doc.city:  # a city-less rate applies to every city
		filters["city"] = doc.city
	calcs = set(frappe.get_all("Costing Rate Line", filters=filters, pluck="parent"))
	if doc.pricing_calculation:
		calcs.add(doc.pricing_calculation)
	_enqueue_open(calcs)


def on_freight_rate_submit(doc, method=None):
	calcs = set(
		frappe.get_all(
			"Costing Delivery Line",
			filters={
				"parenttype": "Pricing Calculation",
				"source_address": doc.source_address,
				"destination_address": doc.destination_address,
			},
			pluck="parent",
		)
	)
	if doc.get("pricing_calculation"):
		calcs.add(doc.pricing_calculation)
	_enqueue_open(calcs)


def _enqueue_open(calcs):
	if not calcs:
		return
	open_calcs = frappe.get_all(
		"Pricing Calculation",
		filters={"name": ["in", list(calcs)], "docstatus": 0, "mode": ["in", OPEN_MODES]},
		pluck="name",
	)
	for name in open_calcs:
		frappe.enqueue(
			"mpd_customizations.costing.services.rate_arrival.reevaluate",
			pricing_calculation=name,
			queue="short",
			job_id=f"costing-reevaluate::{name}",
			deduplicate=True,
			enqueue_after_commit=True,
		)


def reevaluate(pricing_calculation):
	from mpd_customizations.costing.services.config import get_config
	from mpd_customizations.costing.services.costing_engine import CostingEngine
	from mpd_customizations.costing.services.rate_source_registry import get_default_registry

	if frappe.db.get_value("Pricing Calculation", pricing_calculation, "docstatus") != 0:
		return
	CostingEngine(get_default_registry(), get_config()).evaluate(pricing_calculation, "rate_arrival")
