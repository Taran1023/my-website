"""Unit tests for INVENTRA 360 analytics and What-If simulation engine."""

from __future__ import annotations

import unittest

from analytics import compute_dashboard_summary, compute_sku_metrics, simulate_what_if


class TestAnalytics(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_skus = [
            {
                "id": 1,
                "sku_code": "INV-T1",
                "name": "Critical Scanner",
                "category": "Hardware",
                "supplier_id": 1,
                "supplier_name": "Vindhya Smart",
                "unit_cost": 3000.0,
                "selling_price": 5000.0,
                "on_hand": 10,
                "allocated": 2,
                "lead_time_days": 7,
                "safety_stock_days": 5,
                "max_stock_days": 45,
                "holding_cost_pct": 0.22,
            },
            {
                "id": 2,
                "sku_code": "INV-T2",
                "name": "Surplus Boxes",
                "category": "Packaging",
                "supplier_id": 2,
                "supplier_name": "Sahyadri Pack",
                "unit_cost": 100.0,
                "selling_price": 180.0,
                "on_hand": 500,
                "allocated": 0,
                "lead_time_days": 4,
                "safety_stock_days": 5,
                "max_stock_days": 30,
                "holding_cost_pct": 0.22,
            },
        ]
        self.sample_movements = [
            {"sku_id": 1, "movement_type": "sale", "quantity": 60, "sim_day": 25},
            {"sku_id": 2, "movement_type": "sale", "quantity": 60, "sim_day": 25},
        ]

    def test_sku_metrics_status_eoq_and_excess_capital(self) -> None:
        metrics = compute_sku_metrics(self.sample_skus, self.sample_movements, sim_day=30)
        by_code = {m["sku_code"]: m for m in metrics}

        scanner = by_code["INV-T1"]
        self.assertEqual(scanner["status"], "Stockout Risk")
        self.assertGreater(scanner["eoq"], 0)
        self.assertGreater(scanner["suggested_reorder_qty"], 0)
        self.assertEqual(scanner["abc_class"], "A")

        boxes = by_code["INV-T2"]
        self.assertEqual(boxes["status"], "Overstock")
        # 2/day avg * 30 max_days = 60 target -> 440 excess units * ₹100 = ₹44,000
        self.assertEqual(boxes["excess_units"], 440)
        self.assertEqual(boxes["excess_capital_inr"], 44000.0)

    def test_what_if_markdown_simulation_frees_capital(self) -> None:
        metrics = compute_sku_metrics(self.sample_skus, self.sample_movements, sim_day=30)
        sim = simulate_what_if(metrics, discount_pct=20.0, demand_lift_pct=100.0, horizon_days=30)
        self.assertEqual(sim["sku_count"], 2)
        self.assertGreater(sim["capital_freed_inr"], 0)
        self.assertGreater(sim["projected_revenue_inr"], 0)

        summary = compute_dashboard_summary(metrics, [], [], sim_day=30)
        self.assertEqual(summary["total_excess_capital_inr"], 44000.0)
        self.assertEqual(summary["status_counts"]["Stockout Risk"], 1)


if __name__ == "__main__":
    unittest.main()
