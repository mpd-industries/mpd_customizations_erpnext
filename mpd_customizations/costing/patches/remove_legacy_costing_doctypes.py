import frappe

LEGACY = ("Costing Material Line", "Costing Combination")


def execute():
	"""The engine keeps combinations in `costing_raw`; these two doctypes were never written to."""
	for doctype in LEGACY:
		if not frappe.db.exists("DocType", doctype):
			continue
		if frappe.db.table_exists(doctype) and frappe.db.count(doctype):
			# Never expected, but never drop data.
			continue
		frappe.delete_doc("DocType", doctype, force=True, ignore_missing=True)
