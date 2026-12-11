"""Pricing a run at public list prices and summarising repeated runs."""

import unittest
from pathlib import Path

from benchmark.costs import Pricing, lake_cost_upper_bound, load_pricing, model_cost, spread

PRICING = Pricing(
    input_per_million=0.12, cached_input_per_million=0.012, output_per_million=0.60, lake_per_gb_analyzed=0.00625
)


class ModelCostTests(unittest.TestCase):
    def test_cached_input_is_billed_at_the_cached_price(self):
        cost = model_cost(PRICING, input_tokens=1_000_000, cached_input_tokens=400_000, output_tokens=100_000)

        self.assertAlmostEqual(cost, 0.6 * 0.12 + 0.4 * 0.012 + 0.1 * 0.60)

    def test_run_of_experiment_03_costs_about_two_cents(self):
        self.assertAlmostEqual(model_cost(PRICING, 102_307, 0, 7_454), 0.0167, places=4)


class LakeCostTests(unittest.TestCase):
    def test_bound_counts_all_lake_data_per_query(self):
        self.assertAlmostEqual(lake_cost_upper_bound(PRICING, lake_queries=17, lake_data_gb=2.0), 17 * 2.0 * 0.00625)


class SpreadTests(unittest.TestCase):
    def test_min_median_max(self):
        self.assertEqual(spread([30.0, 10.0, 20.0]), (10.0, 20.0, 30.0))


class PricingFileTests(unittest.TestCase):
    def test_the_repository_pricing_file_loads(self):
        pricing = load_pricing(Path(__file__).resolve().parents[1] / "eval" / "pricing.json")

        self.assertEqual(pricing.output_per_million, 0.60)


if __name__ == "__main__":
    unittest.main()
