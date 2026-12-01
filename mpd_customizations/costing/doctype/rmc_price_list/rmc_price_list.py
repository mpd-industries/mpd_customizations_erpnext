import frappe
from frappe.model.document import Document
from frappe.utils import get_first_day, getdate


class RMCPriceList(Document):
	def autoname(self):
		# One list per month: RMC-2026-12.
		self.month = get_first_day(self.month)
		self.name = f"RMC-{getdate(self.month):%Y-%m}"
