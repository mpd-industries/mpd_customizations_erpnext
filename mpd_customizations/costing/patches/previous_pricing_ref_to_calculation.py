import frappe


def execute():
	"""`previous_pricing_ref` now links to Pricing Calculation, which is what the code always stored.

	Any value that names a Pricing Request instead is moved to that request's calculation.
	"""
	rows = frappe.get_all(
		"Pricing Request",
		filters={"previous_pricing_ref": ["is", "set"]},
		fields=["name", "previous_pricing_ref"],
	)
	for row in rows:
		ref = row.previous_pricing_ref
		if frappe.db.exists("Pricing Calculation", ref):
			continue
		calc = frappe.db.get_value("Pricing Request", ref, "pricing_calculation")
		frappe.db.set_value(
			"Pricing Request", row.name, "previous_pricing_ref", calc or None, update_modified=False
		)
