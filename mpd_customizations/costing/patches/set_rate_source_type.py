import frappe


def execute():
	"""Rate lines can now point at a Purchase Order too; every existing source is a Material Rate."""
	frappe.db.sql(
		"""update `tabCosting Rate Line` set rate_source_type = 'Material Rate'
		where ifnull(rate_source_ref, '') != '' and ifnull(rate_source_type, '') = ''"""
	)
