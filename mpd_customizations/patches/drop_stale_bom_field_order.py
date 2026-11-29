import frappe


def execute():
	"""Drop the BOM field order frozen before ERPNext renamed scrap items."""
	frappe.delete_doc_if_exists("Property Setter", "BOM-main-field_order")
	frappe.clear_cache(doctype="BOM")
