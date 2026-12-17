"""Pure inventory analytics, EOQ, ABC classification, and What-If simulation engine."""

from __future__ import annotations

import math
from typing import Any

from database import DEFAULT_ORDERING_COST_INR


def compute_sku_metrics(
    skus: list[dict[str, Any]],
    movements: list[dict[str, Any]],
    sim_day: int,
    ordering_cost_inr: float = DEFAULT_ORDERING_COST_INR,
) -> list[dict[str, Any]]:
    """Compute inventory intelligence KPIs and ABC class for every SKU."""
    window_days = max(1, min(30, sim_day))
    min_day = max(1, sim_day - window_days + 1)

    sales_by_sku: dict[int, int] = {}
    for mv in movements:
        if mv["movement_type"] == "sale" and mv["sim_day"] >= min_day:
            sid = mv["sku_id"]
            sales_by_sku[sid] = sales_by_sku.get(sid, 0) + int(mv["quantity"])

    enriched: list[dict[str, Any]] = []
    for sku in skus:
        sid = sku["id"]
        total_sold = sales_by_sku.get(sid, 0)
        avg_daily = round(total_sold / window_days, 2)
        on_hand = int(sku["on_hand"])
        allocated = int(sku["allocated"])
        available = max(0, on_hand - allocated)
        unit_cost = float(sku["unit_cost"])
        selling_price = float(sku["selling_price"])
        lead_time = int(sku["lead_time_days"])
        safety_days = int(sku["safety_stock_days"])
        max_days = int(sku["max_stock_days"])
        holding_pct = float(sku.get("holding_cost_pct", 0.22))

        if avg_daily > 0:
            days_of_supply = round(available / avg_daily, 1)
        else:
            days_of_supply = 999.0 if available > 0 else 0.0

        reorder_point = round(avg_daily * (lead_time + safety_days))
        annual_demand = avg_daily * 365.0
        holding_cost_unit = max(1.0, unit_cost * holding_pct)
        eoq = round(math.sqrt((2.0 * annual_demand * ordering_cost_inr) / holding_cost_unit)) if annual_demand > 0 else 0

        max_target_units = round(avg_daily * max_days) if avg_daily > 0 else 0
        excess_units = max(0, available - max_target_units) if avg_daily > 0 else max(0, available)
        excess_capital_inr = round(excess_units * unit_cost, 2)
        inventory_value_inr = round(on_hand * unit_cost, 2)
        margin_pct = round(((selling_price - unit_cost) / selling_price) * 100.0, 1) if selling_price > 0 else 0.0
        annual_revenue_inr = round(annual_demand * selling_price, 2)

        if available <= 0 or (avg_daily > 0 and days_of_supply <= lead_time):
            status = "Stockout Risk"
        elif available <= reorder_point:
            status = "Low Stock"
        elif excess_units > 0:
            status = "Overstock"
        else:
            status = "Healthy"

        if status in {"Stockout Risk", "Low Stock"}:
            target_cover = max(1, reorder_point - available + round(avg_daily * 14))
            suggested_reorder_qty = max(eoq, target_cover)
        else:
            suggested_reorder_qty = 0

        enriched.append(
            {
                **sku,
                "available": available,
                "avg_daily_demand": avg_daily,
                "days_of_supply": days_of_supply,
                "reorder_point": reorder_point,
                "eoq": eoq,
                "excess_units": excess_units,
                "excess_capital_inr": excess_capital_inr,
                "inventory_value_inr": inventory_value_inr,
                "margin_pct": margin_pct,
                "annual_revenue_inr": annual_revenue_inr,
                "status": status,
                "suggested_reorder_qty": suggested_reorder_qty,
                "abc_class": "C",
            }
        )

    # Assign ABC classification by cumulative annual revenue contribution
    total_rev = sum(item["annual_revenue_inr"] for item in enriched)
    if total_rev > 0:
        sorted_items = sorted(enriched, key=lambda x: x["annual_revenue_inr"], reverse=True)
        cumulative = 0.0
        for item in sorted_items:
            cumulative += item["annual_revenue_inr"]
            share = cumulative / total_rev
            if share <= 0.70 or item is sorted_items[0]:
                item["abc_class"] = "A"
            elif share <= 0.90:
                item["abc_class"] = "B"
            else:
                item["abc_class"] = "C"

    return enriched


def compute_dashboard_summary(
    sku_metrics: list[dict[str, Any]],
    suppliers: list[dict[str, Any]],
    purchase_orders: list[dict[str, Any]],
    sim_day: int,
    ordering_cost_inr: float = DEFAULT_ORDERING_COST_INR,
) -> dict[str, Any]:
    """Aggregate high-level KPIs, category distribution, and reorder alerts."""
    total_inventory_value_inr = round(sum(s["inventory_value_inr"] for s in sku_metrics), 2)
    total_excess_capital_inr = round(sum(s["excess_capital_inr"] for s in sku_metrics), 2)
    total_units = sum(int(s["on_hand"]) for s in sku_metrics)
    total_available_units = sum(int(s["available"]) for s in sku_metrics)

    status_counts = {"Stockout Risk": 0, "Low Stock": 0, "Healthy": 0, "Overstock": 0}
    abc_counts = {"A": 0, "B": 0, "C": 0}
    category_map: dict[str, dict[str, Any]] = {}

    dos_values: list[float] = []
    for item in sku_metrics:
        st = item["status"]
        status_counts[st] = status_counts.get(st, 0) + 1
        abc = item["abc_class"]
        abc_counts[abc] = abc_counts.get(abc, 0) + 1
        if item["avg_daily_demand"] > 0:
            dos_values.append(float(item["days_of_supply"]))

        cat = item["category"]
        if cat not in category_map:
            category_map[cat] = {"category": cat, "sku_count": 0, "value_inr": 0.0, "excess_inr": 0.0}
        category_map[cat]["sku_count"] += 1
        category_map[cat]["value_inr"] = round(category_map[cat]["value_inr"] + item["inventory_value_inr"], 2)
        category_map[cat]["excess_inr"] = round(category_map[cat]["excess_inr"] + item["excess_capital_inr"], 2)

    avg_days_of_supply = round(sum(dos_values) / len(dos_values), 1) if dos_values else 0.0
    pending_pos = [po for po in purchase_orders if po["status"] == "PENDING"]
    pending_po_value_inr = round(sum(float(po["total_inr"]) for po in pending_pos), 2)

    reorder_alerts = [
        item for item in sku_metrics if item["status"] in {"Stockout Risk", "Low Stock"}
    ]
    reorder_alerts.sort(key=lambda x: (0 if x["status"] == "Stockout Risk" else 1, x["days_of_supply"]))

    overstock_items = [item for item in sku_metrics if item["excess_capital_inr"] > 0]
    overstock_items.sort(key=lambda x: x["excess_capital_inr"], reverse=True)

    return {
        "sim_day": sim_day,
        "ordering_cost_inr": ordering_cost_inr,
        "sku_count": len(sku_metrics),
        "total_units": total_units,
        "total_available_units": total_available_units,
        "total_inventory_value_inr": total_inventory_value_inr,
        "total_excess_capital_inr": total_excess_capital_inr,
        "avg_days_of_supply": avg_days_of_supply,
        "pending_po_count": len(pending_pos),
        "pending_po_value_inr": pending_po_value_inr,
        "status_counts": status_counts,
        "abc_counts": abc_counts,
        "categories": sorted(category_map.values(), key=lambda c: c["value_inr"], reverse=True),
        "reorder_alerts": reorder_alerts,
        "overstock_items": overstock_items,
        "suppliers": suppliers,
    }


def simulate_what_if(
    sku_metrics: list[dict[str, Any]],
    discount_pct: float,
    demand_lift_pct: float,
    horizon_days: int,
    sku_id: int | None = None,
) -> dict[str, Any]:
    """Run a deterministic What-If markdown & demand elasticity simulation."""
    discount_factor = max(0.0, min(0.8, discount_pct / 100.0))
    demand_multiplier = max(0.2, 1.0 + (demand_lift_pct / 100.0))
    horizon = max(1, min(180, horizon_days))

    targets = [s for s in sku_metrics if sku_id is None or s["id"] == sku_id]

    baseline_revenue_inr = 0.0
    projected_revenue_inr = 0.0
    baseline_margin_inr = 0.0
    projected_margin_inr = 0.0
    capital_freed_inr = 0.0
    projected_stockouts = 0
    sku_projections: list[dict[str, Any]] = []

    for item in targets:
        avail = int(item["available"])
        base_daily = float(item["avg_daily_demand"])
        unit_cost = float(item["unit_cost"])
        price = float(item["selling_price"])
        new_price = round(price * (1.0 - discount_factor), 2)

        base_units = min(avail, round(base_daily * horizon))
        sim_daily = base_daily * demand_multiplier
        sim_units = min(avail, round(sim_daily * horizon))

        base_rev = base_units * price
        sim_rev = sim_units * new_price
        base_mgn = base_units * (price - unit_cost)
        sim_mgn = sim_units * (new_price - unit_cost)

        remaining_after = max(0, avail - sim_units)
        if remaining_after == 0 and sim_daily > 0:
            projected_stockouts += 1

        max_target = round(base_daily * int(item["max_stock_days"])) if base_daily > 0 else 0
        before_excess_units = max(0, avail - max_target) if base_daily > 0 else avail
        after_excess_units = max(0, remaining_after - max_target) if base_daily > 0 else remaining_after
        freed_inr = round(max(0, before_excess_units - after_excess_units) * unit_cost, 2)

        baseline_revenue_inr += base_rev
        projected_revenue_inr += sim_rev
        baseline_margin_inr += base_mgn
        projected_margin_inr += sim_mgn
        capital_freed_inr += freed_inr

        sku_projections.append(
            {
                "id": item["id"],
                "sku_code": item["sku_code"],
                "name": item["name"],
                "available_now": avail,
                "baseline_units_sold": base_units,
                "projected_units_sold": sim_units,
                "remaining_units": remaining_after,
                "discounted_price_inr": new_price,
                "projected_revenue_inr": round(sim_rev, 2),
                "projected_margin_inr": round(sim_mgn, 2),
                "capital_freed_inr": freed_inr,
            }
        )

    return {
        "discount_pct": round(discount_pct, 1),
        "demand_lift_pct": round(demand_lift_pct, 1),
        "horizon_days": horizon,
        "sku_count": len(targets),
        "baseline_revenue_inr": round(baseline_revenue_inr, 2),
        "projected_revenue_inr": round(projected_revenue_inr, 2),
        "revenue_delta_inr": round(projected_revenue_inr - baseline_revenue_inr, 2),
        "baseline_margin_inr": round(baseline_margin_inr, 2),
        "projected_margin_inr": round(projected_margin_inr, 2),
        "margin_delta_inr": round(projected_margin_inr - baseline_margin_inr, 2),
        "capital_freed_inr": round(capital_freed_inr, 2),
        "projected_stockouts": projected_stockouts,
        "sku_projections": sorted(sku_projections, key=lambda x: x["capital_freed_inr"], reverse=True),
    }
