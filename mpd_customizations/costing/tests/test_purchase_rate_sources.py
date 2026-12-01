import unittest
from datetime import date
from unittest.mock import patch

from mpd_customizations.costing.services.config import CostingConfig
from mpd_customizations.costing.services.sources import purchase_rate_sources as src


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
		"invoice": order,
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


class TestInvoiceRates(unittest.TestCase):
	def test_invoice_is_a_rate_too(self):
		with (
			patch.object(src, "get_config", return_value=_config()),
			patch(
				"mpd_customizations.costing.services.rm_insights.purchase_history",
				return_value=[_line("PINV-1", "S1", date(2026, 6, 20), 90.0)],
			),
		):
			[opt] = src.PurchaseInvoiceRateSource().batch_resolve([("RM", "Pune")], date(2026, 6, 30))[
				("RM", "Pune")
			]
		self.assertEqual(
			(opt.rate_source_type, opt.rate_source_ref, opt.rate_freshness),
			("Purchase Invoice", "PINV-1", "Current"),
		)


class TestMostRecentWins(unittest.TestCase):
	"""The registry takes the newest price across sources, not the cheapest."""

	def _pick(self, *options):
		from mpd_customizations.costing.services.rate_source_registry import RateSourceRegistry

		class Fixed:
			priority = 0

			def batch_resolve(self, pairs, pricing_dt):
				return {pairs[0]: list(options)}

		return RateSourceRegistry([Fixed()]).batch_resolve([("RM", "Indore")], date(2026, 6, 30))[
			("RM", "Indore")
		]

	def _opt(self, kind, day, rate, freshness="Current"):
		from mpd_customizations.costing.services.rate_option import RateOption

		return RateOption(
			item="RM",
			city="Indore",
			delivered_rate=rate,
			rate_60d_equivalent=rate,
			valid_from=day,
			rate_freshness=freshness,
			rate_source_type=kind,
			rate_source_ref=f"{kind}-{day}",
		)

	def test_new_quote_beats_last_months_invoice(self):
		best = self._pick(
			self._opt("Purchase Invoice", date(2026, 5, 20), 90.0),
			self._opt("Material Rate", date(2026, 6, 25), 110.0),
		)
		self.assertEqual(best.rate_source_type, "Material Rate")

	def test_new_invoice_beats_older_cheaper_quote(self):
		best = self._pick(
			self._opt("Material Rate", date(2026, 5, 1), 80.0),
			self._opt("Purchase Invoice", date(2026, 6, 20), 95.0),
		)
		self.assertEqual(best.rate_source_type, "Purchase Invoice")

	def test_same_day_quote_then_order_then_invoice(self):
		day = date(2026, 6, 20)
		best = self._pick(
			self._opt("Purchase Invoice", day, 80.0),
			self._opt("Purchase Order", day, 85.0),
			self._opt("Material Rate", day, 90.0),
		)
		self.assertEqual(best.rate_source_type, "Material Rate")

	def test_newest_is_used_even_if_expired(self):
		best = self._pick(
			self._opt("Material Rate", date(2026, 1, 1), 70.0),
			self._opt("Purchase Order", date(2026, 3, 1), 100.0, "Expired"),
		)
		self.assertEqual(best.rate_source_type, "Purchase Order")

	def test_missing_placeholder_never_wins(self):
		best = self._pick(
			self._opt("Material Rate", date(2026, 6, 30), 0.0, "Missing"),
			self._opt("Purchase Invoice", date(2026, 2, 1), 50.0, "Expired"),
		)
		self.assertEqual(best.rate_source_type, "Purchase Invoice")
