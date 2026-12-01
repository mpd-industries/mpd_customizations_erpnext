import frappe
from frappe.utils import add_months, getdate, today

from mpd_customizations.costing.services import rm_insights


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = _get_columns()
	data = _get_data(filters)
	chart = _get_chart(filters) if filters.get("item") else None
	return columns, data, None, chart


def _get_chart(filters):
	"""Monthly: what we paid (purchase invoices) against what suppliers quoted (Material Rates)."""
	since = filters.get("from_date") or add_months(today(), -24)
	paid = rm_insights.purchase_history([filters.item], since)
	quoted = rm_insights.material_rate_history([filters.item], city=filters.get("city"), since=since)
	months = sorted(
		{getdate(p["date"]).strftime("%Y-%m") for p in paid}
		| {getdate(q.valid_from).strftime("%Y-%m") for q in quoted}
	)
	if len(months) < 2:
		return None

	def paid_in(month):
		rows = [p for p in paid if getdate(p["date"]).strftime("%Y-%m") == month]
		qty = sum(p["qty"] for p in rows)
		return round(sum(p["rate"] * p["qty"] for p in rows) / qty, 2) if qty else None

	def quoted_in(month):
		# The cheapest rate valid on the 15th of the month.
		day = getdate(f"{month}-15")
		valid = [
			q.delivered_rate
			for q in quoted
			if getdate(q.valid_from) <= day and (not q.valid_to or getdate(q.valid_to) >= day)
		]
		return round(min(valid), 2) if valid else None

	return {
		"type": "line",
		"data": {
			"labels": months,
			"datasets": [
				{"name": "Paid (purchase invoices)", "values": [paid_in(m) for m in months]},
				{"name": "Quoted (Material Rate)", "values": [quoted_in(m) for m in months]},
			],
		},
		"lineOptions": {"spline": 0, "dotSize": 4},
	}


def _get_columns():
	return [
		{"fieldname": "item", "label": "Item", "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "item_name", "label": "Item Name", "fieldtype": "Data", "width": 180},
		{"fieldname": "city", "label": "City", "fieldtype": "Link", "options": "City", "width": 100},
		{
			"fieldname": "supplier",
			"label": "Supplier",
			"fieldtype": "Link",
			"options": "Supplier",
			"width": 150,
		},
		{"fieldname": "rate_type", "label": "Rate Type", "fieldtype": "Data", "width": 130},
		{"fieldname": "ex_works_rate", "label": "Ex-Works Rate", "fieldtype": "Currency", "width": 110},
		{"fieldname": "freight_per_unit", "label": "Freight/Unit", "fieldtype": "Currency", "width": 100},
		{"fieldname": "delivered_rate", "label": "Delivered Rate", "fieldtype": "Currency", "width": 120},
		{
			"fieldname": "rate_60d_equivalent",
			"label": "Rate @ 60d Credit",
			"fieldtype": "Currency",
			"width": 130,
		},
		{"fieldname": "credit_days", "label": "Credit Days", "fieldtype": "Int", "width": 90},
		{"fieldname": "lead_time_days", "label": "Lead Time", "fieldtype": "Int", "width": 80},
		{"fieldname": "valid_from", "label": "Valid From", "fieldtype": "Datetime", "width": 140},
		{"fieldname": "valid_to", "label": "Valid To", "fieldtype": "Datetime", "width": 140},
		{"fieldname": "status", "label": "Status", "fieldtype": "Data", "width": 90},
		{
			"fieldname": "name",
			"label": "Document",
			"fieldtype": "Link",
			"options": "Material Rate",
			"width": 140,
		},
	]


def _get_data(filters):
	db_filters = {}

	if filters.get("item"):
		db_filters["item"] = filters["item"]
	if filters.get("supplier"):
		db_filters["supplier"] = filters["supplier"]
	if filters.get("from_date"):
		db_filters["valid_from"] = [">=", filters["from_date"]]
	if filters.get("to_date"):
		if "valid_from" in db_filters:
			pass  # single filter; use get_all with multiple filters
		db_filters["valid_to"] = ["<=", filters["to_date"]]

	records = frappe.get_all(
		"Material Rate",
		filters=db_filters,
		fields=[
			"name",
			"item",
			"item_name",
			"city",
			"supplier",
			"rate_type",
			"ex_works_rate",
			"freight_per_unit",
			"delivered_rate",
			"rate_60d_equivalent",
			"credit_days",
			"lead_time_days",
			"valid_from",
			"valid_to",
			"docstatus",
		],
		order_by="valid_from desc",
	)

	today_dt = getdate(today())
	result = []
	for r in records:
		if r.docstatus == 0:
			status = "Pending"
		elif r.docstatus == 2:
			status = "Cancelled"
		elif r.valid_to is None or getdate(r.valid_to) >= today_dt:
			status = "Current"
		else:
			status = "Expired"

		# Apply status filter
		status_filter = filters.get("status")
		if status_filter and status_filter != "All" and status != status_filter:
			continue

		# A rate without a city holds in every city.
		if filters.get("city") and r.city and r.city != filters["city"]:
			continue

		row = dict(r)
		row["status"] = status
		result.append(row)

	return result
