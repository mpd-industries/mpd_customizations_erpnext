"""Unit tests for the Costing Workbench's pure logic: no database needed."""

import unittest
from datetime import date, timedelta
from unittest.mock import patch

import frappe

from mpd_customizations.costing.api import workbench
from mpd_customizations.costing.doctype.pricing_request import pricing_request
from mpd_customizations.costing.services import rm_insights


def _combo(**kw):
	base = {
		"bom": "BOM-1",
		"gross_rm_cost_per_kg": 100.0,
		"process_loss_amount_per_kg": 2.0,
		"scrap_credits_per_kg": -3.0,
		"processing_cost_per_kg": 10.0,
		"packaging_cost_per_kg": 5.0,
		"outward_freight_per_kg": 1.0,
		"delivery_cost_per_kg": 2.0,
		"additional_charges_per_kg": 4.0,
		"credit_charge_per_kg": 1.5,
		"commission_per_kg": 3.0,
		"margin_per_kg": 12.0,
	}
	base.update(kw)
	base["selling_price_per_kg"] = sum(v for k, v in base.items() if k.endswith("_per_kg"))
	return base


class TestPriceHeads(unittest.TestCase):
	def test_heads_add_up_to_the_selling_price(self):
		combo = _combo()
		heads = workbench._heads(combo)
		self.assertAlmostEqual(sum(h["amount"] for h in heads), combo["selling_price_per_kg"])

	def test_freight_joins_outward_and_delivery(self):
		heads = {h["key"]: h["amount"] for h in workbench._heads(_combo())}
		self.assertEqual(heads["freight"], 3.0)

	def test_scrap_is_a_credit(self):
		heads = {h["key"]: h["amount"] for h in workbench._heads(_combo())}
		self.assertEqual(heads["scrap"], -3.0)

	def test_old_costings_without_the_rm_split(self):
		combo = _combo()
		del combo["gross_rm_cost_per_kg"]
		combo["rm_cost_per_kg"] = 99.0
		heads = {h["key"]: h["amount"] for h in workbench._heads(combo)}
		self.assertEqual(heads["gross_rm"], 99.0)

	def test_no_combo(self):
		self.assertEqual(workbench._heads(None), [])


class TestMergeMaterials(unittest.TestCase):
	def test_an_rm_on_two_bom_lines_is_one_row(self):
		lines = [
			{
				"item": "A",
				"item_name": "A",
				"qty_per_kg_output": 0.2,
				"working_rate": 10,
				"amount_per_kg": 2.0,
			},
			{
				"item": "A",
				"item_name": "A",
				"qty_per_kg_output": 0.1,
				"working_rate": 10,
				"amount_per_kg": 1.0,
			},
			{
				"item": "B",
				"item_name": "B",
				"qty_per_kg_output": 0.5,
				"working_rate": 4,
				"amount_per_kg": 2.0,
			},
		]
		rows = {r["item"]: r for r in workbench._merge_materials(lines)}
		self.assertEqual(len(rows), 2)
		self.assertAlmostEqual(rows["A"]["qty_per_kg"], 0.3)
		self.assertAlmostEqual(rows["A"]["amount"], 3.0)

	def test_scrap_stays_apart_from_the_same_item_as_input(self):
		lines = [
			{"item": "A", "qty_per_kg_output": 0.2, "amount_per_kg": 2.0, "is_scrap": 0},
			{"item": "A", "qty_per_kg_output": 0.05, "amount_per_kg": -0.5, "is_scrap": 1},
		]
		self.assertEqual(len(workbench._merge_materials(lines)), 2)


class TestPriceSeries(unittest.TestCase):
	def test_change_against_the_price_a_month_before(self):
		d = date(2026, 6, 30)
		points = [(d - timedelta(days=40), 100.0), (d - timedelta(days=10), 105.0), (d, 110.0)]
		self.assertAlmostEqual(rm_insights._change_pct(points, 30), 10.0)

	def test_no_history_no_change(self):
		self.assertIsNone(rm_insights._change_pct([], 30))
		self.assertIsNone(rm_insights._change_pct([(date(2026, 6, 1), 100.0)], 30))

	def test_price_on_a_day_is_the_last_one_known(self):
		points = [(date(2026, 1, 1), 1.0), (date(2026, 2, 1), 2.0)]
		self.assertEqual(rm_insights._price_on(points, date(2026, 1, 20)), 1.0)
		self.assertIsNone(rm_insights._price_on(points, date(2025, 12, 31)))

	def test_spark_carries_a_price_through_months_without_one(self):
		with patch.object(rm_insights, "today", return_value="2026-12-15"):
			spark = rm_insights._monthly_spark([(date(2026, 1, 10), 50.0), (date(2026, 11, 5), 60.0)])
		self.assertEqual(len(spark), rm_insights.SPARK_MONTHS)
		self.assertEqual(spark[0], 50.0)  # January
		self.assertEqual(spark[5], 50.0)  # carried
		self.assertEqual(spark[-2], 60.0)  # November
		self.assertEqual(spark[-1], 60.0)  # carried into December


def _rate(name, rate, start, end, city="Indore", eq=None):
	return {
		"name": name,
		"supplier": f"S-{name}",
		"city": city,
		"delivered_rate": rate,
		"rate_60d_equivalent": eq if eq is not None else rate,
		"credit_days": 60,
		"valid_from": start,
		"valid_to": end,
	}


class TestCurrentRate(unittest.TestCase):
	def setUp(self):
		patcher = patch.object(rm_insights, "today", return_value="2026-06-15")
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_cheapest_valid_rate_wins(self):
		rates = [
			_rate("A", 110, "2026-06-01", "2026-06-30"),
			_rate("B", 100, "2026-06-01", None),
			_rate("C", 90, "2026-01-01", "2026-03-31"),  # expired
		]
		r = rm_insights._current_rate(rates)
		self.assertEqual((r["name"], r["freshness"]), ("B", "Current"))

	def test_compares_at_60_day_credit(self):
		rates = [_rate("A", 100, "2026-06-01", None, eq=104), _rate("B", 102, "2026-06-01", None, eq=101)]
		self.assertEqual(rm_insights._current_rate(rates)["name"], "B")

	def test_falls_back_to_the_latest_expired(self):
		rates = [_rate("A", 90, "2026-01-01", "2026-02-28"), _rate("B", 95, "2026-03-01", "2026-05-31")]
		r = rm_insights._current_rate(rates)
		self.assertEqual((r["name"], r["freshness"]), ("B", "Expired"))

	def test_scoped_to_the_city(self):
		rates = [_rate("A", 80, "2026-06-01", None, city="Pune")]
		self.assertIsNone(rm_insights._current_rate(rates, city="Indore"))


class _Row(frappe._dict):
	pass


class _Doc(frappe._dict):
	"""Enough of a Document for copy_previous_costing."""

	def append(self, table, row):
		self.setdefault(table, []).append(_Row(row))

	def set(self, key, value):
		self[key] = value


class TestCopyPreviousCosting(unittest.TestCase):
	def _prev(self, processor="P1", city="Indore"):
		return _Doc(
			processor=processor,
			city=city,
			selected_combination="BOM-2",
			preferred_bom="BOM-1",
			customer_credit_rate_pct=16,
			margin_type="% of Ex-Factory Cost",
			margin_rate=8,
			credit_days=45,
			additional_charges=[_Row(description="Testing", basis="Per kg of Output", rate=2)],
			scrap_lines=[_Row(item="SCRAP", item_name="Scrap", uom="Kg", rate_per_kg=7, notes="")],
			processing_lines=[_Row(processor="P1", working_charge_per_kg=13, fetched_charge_per_kg=12)],
			packaging_lines=[],
			delivery_lines=[_Row(source_address="A", destination_address="B", working_freight_per_kg=4)],
			rate_lines=[
				_Row(
					item="RM1", city="Indore", fetched_rate=100, working_rate=95, override_reason="negotiated"
				),
				_Row(item="RM2", city="Indore", fetched_rate=50, working_rate=50, override_reason=""),
			],
		)

	def _copy(self, prev, processor="P1", city="Indore", customer_product=None):
		pc = _Doc(processor=processor, city=city, customer_product_ref=customer_product)
		with patch.object(pricing_request.frappe, "get_doc", return_value=prev):
			pricing_request.copy_previous_costing(pc, "PC-OLD")
		return pc

	def test_carries_overrides_scrap_charges_and_margin(self):
		pc = self._copy(self._prev())
		self.assertEqual([r.item for r in pc.rate_lines], ["RM1"])  # only the overridden rate
		self.assertEqual(pc.rate_lines[0].override_reason, "negotiated")
		self.assertEqual(pc.scrap_lines[0].rate_per_kg, 7)
		self.assertEqual(pc.additional_charges[0].description, "Testing")
		self.assertEqual((pc.margin_type, pc.margin_rate), ("% of Ex-Factory Cost", 8))
		self.assertEqual(pc.preferred_bom, "BOM-2")  # the formulation picked last time
		self.assertEqual(pc.credit_days, 45)

	def test_new_processor_gets_its_own_processing_and_freight(self):
		pc = self._copy(self._prev(), processor="P2")
		self.assertEqual(pc.get("processing_lines"), None)
		self.assertEqual(pc.get("delivery_lines"), None)
		self.assertEqual(len(pc.scrap_lines), 1)

	def test_rate_overrides_stay_in_their_city(self):
		pc = self._copy(self._prev(), city="Pune")
		self.assertEqual(pc.rate_lines, [])

	def test_customer_quotes_keep_the_customer_products_credit_days(self):
		pc = self._copy(self._prev(), customer_product="CPR-1")
		self.assertIsNone(pc.get("credit_days"))


class TestRmcMassBalance(unittest.TestCase):
	def _warn(self, qty, inputs, uom="Kg"):
		from mpd_customizations.costing.services.rmc_price_list import _mass_balance_warning

		bom = frappe._dict(quantity=qty)
		return _mass_balance_warning(bom, [frappe._dict(stock_qty=q) for q in inputs], uom)

	def test_normal_formulation_passes(self):
		self.assertEqual(self._warn(100, [60, 41]), "")

	def test_condensation_loss_passes(self):
		self.assertEqual(self._warn(30.6, [100]), "")

	def test_percentages_under_quantity_one_is_flagged(self):
		self.assertIn("100.0×", self._warn(1, [60, 40]))

	def test_other_units_are_not_judged(self):
		self.assertEqual(self._warn(1, [60, 40], uom="Nos"), "")
