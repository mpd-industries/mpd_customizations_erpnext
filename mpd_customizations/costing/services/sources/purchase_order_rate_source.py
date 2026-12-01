"""Submitted Purchase Orders as rates: what a supplier agreed to, for every city.

Each supplier's latest PO for an item is one option, priced per stock UOM. It is Current for
`po_rate_validity_days` after the order date (Costing Configuration, default 90), Expired after.
Credit days come from the PO's payment schedule, so it compares with Material Rates at 60 days.
"""

from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Tuple

from frappe.utils import add_days, add_months, getdate

from mpd_customizations.costing.services.config import get_config
from mpd_customizations.costing.services.cost_calculator import compute_equalized_rate
from mpd_customizations.costing.services.rate_option import RateOption
from mpd_customizations.costing.services.sources.base import BaseRateSource

LOOKBACK_MONTHS = 24


class PurchaseOrderRateSource(BaseRateSource):
	source_type = "Purchase Order"
	priority = 20

	def can_resolve(self, item: str, city: str, pricing_dt: datetime) -> bool:
		return True

	def resolve(self, item: str, city: str, pricing_dt: datetime) -> List[RateOption]:
		return self.batch_resolve([(item, city)], pricing_dt).get((item, city), [])

	def batch_resolve(
		self,
		pairs: List[Tuple[str, str]],
		pricing_dt: datetime,
	) -> Dict[Tuple[str, str], List[RateOption]]:
		from mpd_customizations.costing.services.rm_insights import purchase_order_history

		if not pairs:
			return {}
		config = get_config()
		day = getdate(pricing_dt)
		lines = purchase_order_history(list({p[0] for p in pairs}), add_months(day, -LOOKBACK_MONTHS))

		# The latest order per item and supplier (history is oldest first).
		latest: Dict[Tuple[str, str], dict] = {}
		for line in lines:
			if getdate(line["date"]) <= day:
				latest[(line["item"], line["supplier"])] = line
		by_item = defaultdict(list)
		for (item, _supplier), line in latest.items():
			by_item[item].append(line)

		result = {}
		for item, city in pairs:
			result[(item, city)] = [_option(line, city, day, config) for line in by_item.get(item, [])]
		return result


def _option(line, city, day, config) -> RateOption:
	valid_to = add_days(getdate(line["date"]), config.po_rate_validity_days)
	current = getdate(valid_to) >= day
	return RateOption(
		item=line["item"],
		city=city,
		supplier=line["supplier"],
		rate_source_ref=line["order"],
		rate_source_type="Purchase Order",
		delivered_rate=line["rate"],
		rate_60d_equivalent=compute_equalized_rate(
			line["rate"],
			line["credit_days"],
			config.supplier_financing_rate_pct,
			config.credit_benefit_rate_pct,
		),
		supplier_credit_days=line["credit_days"],
		valid_from=line["date"],
		valid_to=valid_to,
		rate_freshness="Current" if current else "Expired",
		rate_valid_to=str(valid_to) if current else None,
	)
