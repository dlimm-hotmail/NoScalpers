from typing import Dict, List
import numpy as np
from src.types import Agent
from src.secondary_market import run_secondary_market


def compute_metrics(consumers, scalpers, skus, cfg):
    sku_prices = {s.sku_id: s.retail_price for s in skus}

    # ---- Singles exclusion (fairness metrics only) ----
    exclude = {"Single"} if not cfg.get("include_singles_in_metrics", True) else set()
    def _included(units_dict):
        return sum(v for k, v in units_dict.items() if k not in exclude)

    full_supply  = sum(s.supply for s in skus)                                   # throughput
    total_supply = sum(s.supply for s in skus if s.sku_id not in exclude)        # fairness denominator

    # ---- consumer fulfillment ----
    rates = []
    zero_count = 0
    for a in consumers:
        d = _included(a.desired)                       # << changed (was a.total_desired())
        if d == 0:
            continue
        u = _included(a.items_purchased)               # << changed (was a.total_units())
        r = min(1.0, u / d)
        rates.append(r)
        if u == 0:
            zero_count += 1
    rates_arr = np.array(rates) if rates else np.array([0.0])

    # ---- consumer friction ----
    times = [a.total_time_in_store_min() for a in consumers]
    t_arr = np.array(times) if times else np.array([0.0])
    patience_exits = sum(1 for a in consumers                # << changed (now _included)
                         if a.total_time_in_store_min() > a.patience_ceiling_min
                         and _included(a.items_purchased) < _included(a.desired))

    # ---- scalper extraction ----
    scalper_units = sum(_included(a.items_purchased) for a in scalpers)   # << changed
    scalper_hours = sum(a.labor_minutes() for a in scalpers) / 60.0
    legacy_hours = sum(a.total_time_in_store_min() for a in scalpers) / 60.0
    resale = run_secondary_market(scalpers, consumers, cfg)

    # ---- store revenue (keep Singles: throughput) ----
    revenue = sum(a.total_spend(sku_prices) for a in consumers + scalpers)

    return {
        "collectors_joined": len(consumers),
        "scalpers_joined": len(scalpers),
        "fulfillment_mean": float(rates_arr.mean()),
        "fulfillment_p90": float(np.percentile(rates_arr, 90)),
        "fulfillment_zero_rate": zero_count / max(1, len(rates)),
        "friction_mean_min": float(t_arr.mean()),
        "friction_p90_min": float(np.percentile(t_arr, 90)),
        "patience_exits": patience_exits,
        "scalper_units": scalper_units,
        "scalper_profit": resale["secondary_profit"] / len(scalpers) if scalpers else 0.0,
        "scalper_share": scalper_units / max(1, total_supply),            # filtered
        "scalper_hours": scalper_hours,
        "legacy_scalper_hours": legacy_hours,
        "failed_scalper_passes": sum(a.failed_passes for a in scalpers),
        "failed_passes": sum(a.failed_passes for a in consumers + scalpers),
        "store_revenue": revenue,
        "units_sold": full_supply - sum(s.remaining for s in skus),       # full (throughput)
    }
