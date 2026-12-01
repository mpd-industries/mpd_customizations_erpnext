import unittest
from datetime import date
from unittest.mock import patch

from mpd_customizations.costing.services.config import CostingConfig
from mpd_customizations.costing.services.sources import purchase_order_rate_source as src


def _config():
	return CostingConfig(
		engine_version="1",
		supplier_financing_rate_pct=12.0,
		credit_benefit_rate_pct=8.0,
		customer_credit_rate_pct=16.0,
		auto_exclusion_threshold_pct=15.0,
		formulation_switch_threshold_pct=5.0,
		default_valid_to="End of Month",
		default_valid_to_days=30,
		rate_expiry_warning_days=30,
		po_rate_validity_days=90,
	)


def _line(order, supplier, day, rate, credit=60):
	return {
		"item": "RM",
		"order": order,
		"supplier": supplier,
		"date": day,
		"rate": rate,
		"credit_days": credit,
	}


class TestPurchaseOrderRates(unittest.TestCase):
	def _resolve(self, lines, day=date(2026, 6, 30)):
		with (
			patch.object(src, "get_config", return_value=_config()),
			patch(
				"mpd_customizations.costing.services.rm_insights.purchase_order_history",
				return_value=lines,
			),
		):
			return src.PurchaseOrderRateSource().batch_resolve([("RM", "Indore")], day)[("RM", "Indore")]

	def test_recent_order_is_a_current_rate_for_any_city(self):
		[opt] = self._resolve([_line("PO-1", "S1", date(2026, 6, 1), 100.0)])
		self.assertEqual(
			(opt.rate_freshness, opt.rate_source_type, opt.rate_source_ref),
			("Current", "Purchase Order", "PO-1"),
		)
		self.assertEqual(opt.city, "Indore")

	def test_old_order_is_expired(self):
		[opt] = self._resolve([_line("PO-1", "S1", date(2026, 1, 1), 100.0)])
		self.assertEqual(opt.rate_freshness, "Expired")

	def test_latest_order_per_supplier(self):
		opts = self._resolve(
			[
				_line("PO-1", "S1", date(2026, 5, 1), 100.0),
				_line("PO-2", "S1", date(2026, 6, 1), 104.0),
				_line("PO-3", "S2", date(2026, 6, 10), 99.0),
			]
		)
		self.assertEqual(sorted(o.rate_source_ref for o in opts), ["PO-2", "PO-3"])

	def test_credit_terms_equalised_to_60_days(self):
		[cash] = self._resolve([_line("PO-1", "S1", date(2026, 6, 1), 100.0, credit=0)])
		self.assertGreater(cash.rate_60d_equivalent, 100.0)  # no credit costs money

	def test_future_orders_are_ignored(self):
		self.assertEqual(self._resolve([_line("PO-1", "S1", date(2026, 7, 5), 100.0)]), [])
