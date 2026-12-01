import itertools
import json
import numpy as np
from src.config import load_config, validate
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate

SEEDS = 8


def apply_ram_profile(base_cfg: dict, spend_cap, per_sku, total_qty,
                      ticket_mode: str, coupon_n, cooldown_min) -> dict:
    cfg = dict(base_cfg)
    cfg["collusion_enabled"] = True
    cfg["ram_enabled"] = False
    cfg["desperation_max_mult"] = 2.5
    cfg["wave_times_hours"] = [3.0, 5.0, 7.0, 9.0]
    cfg["app_coupon_exempt_skus"] = ["Single"]
    cfg["ticket_mode"] = ticket_mode

    if spend_cap is None:
        cfg["spend_cap_enabled"] = False
    else:
        cfg["spend_cap_enabled"] = True
        cfg["spend_cap_dollars"] = float(spend_cap)

    if per_sku is None:
        cfg["per_sku_qty_limit_enabled"] = False
    else:
        cfg["per_sku_qty_limit_enabled"] = True
        cfg["per_sku_qty_limit"] = int(per_sku)

    if total_qty is None:
        cfg["total_qty_limit_enabled"] = False
    else:
        cfg["total_qty_limit_enabled"] = True
        cfg["total_qty_limit"] = int(total_qty)

    if coupon_n is None:
        cfg["app_coupon_enabled"] = False
    else:
        n_qty = int(coupon_n)
        cfg["app_coupon_enabled"] = True
        cfg["app_coupon_markup_mult"] = 2.0
        cfg["app_coupon_discount_pct"] = 0.50
        cfg["app_coupon_qty_n"] = n_qty
        cfg["app_coupon_max_qty_m"] = n_qty + 2

    if cooldown_min is None:
        cfg["cooldown_enabled"] = False
    else:
        cfg["cooldown_enabled"] = True
        cfg["timeout_increment_minutes"] = float(cooldown_min)

    return cfg


def eval_combo(base_cfg: dict, spend_cap, per_sku, total_qty,
               ticket_mode: str, coupon_n, cooldown_min) -> dict:
    agg = {}
    for s in range(SEEDS):
        cfg = apply_ram_profile(
            base_cfg, spend_cap, per_sku, total_qty,
            ticket_mode, coupon_n, cooldown_min
        )
        validate(cfg)
        sim = run_one(cfg, seed=s)

        m = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
        m["units_per_hr"] = this_store_rate(sim["scalpers"])

        # True net secondary-market dollar profit per scalper-hour
        total_hours = sum(a.total_time_in_store_min() for a in sim["scalpers"]) / 60.0
        total_profit = sum(getattr(a, "secondary_profit", 0.0) for a in sim["scalpers"])
        m["scalp_dollar_per_hr"] = (total_profit / total_hours) if total_hours > 0 else 0.0

        for k, v in m.items():
            agg.setdefault(k, []).append(v)

    return {k: sum(vs) / len(vs) for k, vs in agg.items()}


def main():
    base_cfg = load_config()

    # Core baselines & single-axis attribution points
    anchors = [
        ("Baseline_No_Limit",        (None, None, None, "none",       None, None)),
        ("Baseline_OtherStore_Sku2", (None, 2,    None, "sequential", None, None)),
        ("Ticketing_Seq_Only",       (None, None, None, "sequential", None, None)),
        ("Ticketing_Rand_Only",      (None, None, None, "random",     None, None)),
        ("Ticketing_Waves_Only",     (None, None, None, "waves",      None, None)),
        ("Waves_Plus_Sku2",          (None, 2,    None, "waves",      None, None)),
        ("Cooldown30_Only",          (None, None, None, "none",       None, 30)),
        ("Coupon1_Only",             (None, None, None, "none",       1,    None)),
    ]

    # Full 4-state screening grid (including waves)
    spend_caps = [None, 180, 240]
    per_skus = [None, 2, 3]
    total_qtys = [None, 10]
    ticket_modes = ["none", "sequential", "random", "waves"]
    coupon_ns = [None, 1]
    cooldowns = [None, 30]

    grid = list(itertools.product(
        spend_caps, per_skus, total_qtys, ticket_modes, coupon_ns, cooldowns
    ))

    results = {}
    print(f"Running {len(anchors)} anchor baselines + {len(grid)} grid combinations ({SEEDS} seeds each)...")

    for label, combo in anchors:
        results[label] = {
            "combo": combo,
            "metrics": eval_combo(base_cfg, *combo),
        }

    for idx, combo in enumerate(grid):
        sc, ps, tq, tm, cn, cd = combo
        label = f"sc={sc}|sku={ps}|tot={tq}|tix={tm}|cpn={cn}|cd={cd}"
        if label not in results:
            results[label] = {
                "combo": combo,
                "metrics": eval_combo(base_cfg, *combo),
            }
        if (idx + 1) % 36 == 0:
            print(f"  Completed {idx + 1}/{len(grid)} grid points...")

    other_units_hr = max(1e-6, results["Baseline_OtherStore_Sku2"]["metrics"]["units_per_hr"])
    other_dollar_hr = max(1e-6, results["Baseline_OtherStore_Sku2"]["metrics"]["scalp_dollar_per_hr"])
    for item in results.values():
        m = item["metrics"]
        m["vs_other_units_pct"] = 100.0 * (m["units_per_hr"] / other_units_hr)
        m["vs_other_dollar_pct"] = 100.0 * (m["scalp_dollar_per_hr"] / other_dollar_hr)

    with open("ram_screen_4state_8seeds.json", "w") as f:
        json.dump(results, f, indent=2)

    # Print Anchors + Top 20 by Collector Fulfillment (with Scalper Share <= 0.45)
    cols = [
        ("Fulfill", "fulfillment_mean", ".3f"),
        ("ZeroRate", "fulfillment_zero_rate", ".3f"),
        ("ScalpShare", "scalper_share", ".3f"),
        ("Units/Hr", "units_per_hr", ".2f"),
        ("Scalp$/Hr", "scalp_dollar_per_hr", ".2f"),
        ("VsOther%", "vs_other_units_pct", ".1f"),
        ("PatExits", "patience_exits", ".2f"),
        ("FricMean", "friction_mean_min", ".1f"),
        ("Revenue", "store_revenue", ".0f"),
    ]

    header = f"{'Profile':<42}" + "".join(f"{c[0]:>10}" for c in cols)
    sep = "-" * len(header)

    print("\n=== ANCHORS & SINGLE-MECHANISM ATTRIBUTION (8 SEEDS) ===")
    print(sep)
    print(header)
    print(sep)
    for label, _ in anchors:
        m = results[label]["metrics"]
        row = f"{label:<42}" + "".join(f"{m[k]:{f'>10{fmt}'}}" for _, k, fmt in cols)
        print(row)

    ranked = sorted(
        [(k, v["metrics"]) for k, v in results.items() if v["metrics"]["scalper_share"] <= 0.45],
        key=lambda kv: (-kv[1]["fulfillment_mean"], kv[1]["units_per_hr"])
    )[:25]

    print("\n=== TOP 25 SCREENED PROFILES (ScalpShare <= 0.45, Ranked by Fulfillment) ===")
    print(sep)
    print(header)
    print(sep)
    for label, m in ranked:
        row = f"{label:<42}" + "".join(f"{m[k]:{f'>10{fmt}'}}" for _, k, fmt in cols)
        print(row)

    print("\nSaved full screening output to: ram_screen_4state_8seeds.json")


if __name__ == "__main__":
    main()