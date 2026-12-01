import unittest

from mpd_customizations.costing.services.cost_calculator import (
	compute_additional_charge_amount,
	compute_credit_charge,
	compute_equalized_rate,
	compute_margin,
	compute_processing_cost,
	compute_rm_line_amount,
	compute_total_commission,
)


class TestComputeRmLineAmount(unittest.TestCase):
	def test_basic(self):
		self.assertAlmostEqual(compute_rm_line_amount(0.5, 100.0), 50.0)

	def test_zero_qty(self):
		self.assertEqual(compute_rm_line_amount(0.0, 100.0), 0.0)

	def test_zero_rate(self):
		self.assertEqual(compute_rm_line_amount(0.5, 0.0), 0.0)


class TestComputeProcessingCost(unittest.TestCase):
	def test_standard(self):
		# 70% solids, ₹18/kg charge → 0.7 × 18 = 12.6
		self.assertAlmostEqual(compute_processing_cost(70.0, 18.0), 12.6)

	def test_ninety_nine_percent_counts_as_hundred(self):
		self.assertAlmostEqual(compute_processing_cost(99.0, 100.0), 100.0)


class TestComputeAdditionalCharge(unittest.TestCase):
	def test_per_kg_output(self):
		self.assertEqual(compute_additional_charge_amount(5.0, "Per kg of Output", 70.0), 5.0)

	def test_per_kg_solids(self):
		self.assertAlmostEqual(compute_additional_charge_amount(10.0, "Per kg of Solids", 70.0), 7.0)

	def test_invalid_basis(self):
		with self.assertRaises(ValueError):
			compute_additional_charge_amount(5.0, "Unknown Basis", 70.0)


class TestEqualizedRate(unittest.TestCase):
	def test_short_credit_costs_more(self):
		# 0d credit → 60 days financed at 12%
		self.assertAlmostEqual(compute_equalized_rate(100.0, 0, 12.0), 100 + 100 * 60 / 365 * 0.12)

	def test_long_credit_costs_less(self):
		# 90d credit → 30 days of benefit at 8%
		self.assertAlmostEqual(compute_equalized_rate(100.0, 90, 12.0), 100 - 100 * 30 / 365 * 0.08)

	def test_baseline_unchanged(self):
		self.assertAlmostEqual(compute_equalized_rate(100.0, 60, 12.0), 100.0)


class TestComputeMargin(unittest.TestCase):
	def test_percent_of_ex_factory_cost(self):
		# The option Customer Product offers: markup on cost.
		self.assertAlmostEqual(compute_margin(200.0, "% of Ex-Factory Cost", 10, 50), 20.0)

	def test_percent_of_sale_price(self):
		# 10% of the final price → cost × 10/90
		self.assertAlmostEqual(compute_margin(90.0, "% of Sale Price", 10, 50), 10.0)

	def test_per_kg_output(self):
		self.assertEqual(compute_margin(90.0, "Per kg of Output", 7, 50), 7)

	def test_per_kg_solids(self):
		self.assertAlmostEqual(compute_margin(90.0, "Per kg of Solids", 10, 40), 4.0)

	def test_no_margin_type(self):
		self.assertEqual(compute_margin(90.0, "", 10, 50), 0.0)

	def test_sale_price_rate_must_be_below_100(self):
		with self.assertRaises(ValueError):
			compute_margin(90.0, "% of Sale Price", 100, 50)


class TestCreditAndCommission(unittest.TestCase):
	def test_first_30_days_free(self):
		self.assertEqual(compute_credit_charge(100.0, 30, 16.0), 0.0)

	def test_credit_beyond_free_days(self):
		self.assertAlmostEqual(compute_credit_charge(100.0, 60, 16.0), 100 * 30 / 365 * 0.16)

	def test_commission_mix(self):
		commissions = [
			{"rate": 10, "commission_type": "% of Sale Price"},
			{"rate": 2, "commission_type": "Per kg of Output"},
		]
		self.assertAlmostEqual(compute_total_commission(commissions, 90.0, 50), 12.0)
