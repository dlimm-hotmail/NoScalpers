import json
import numpy as np
from src.config import load_config, validate
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate, displacement_factor

SEEDS = 30

PROFILES = {
    # 0. Baselines
    "Baseline_No_Limit": {
        "spend_cap": None, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": None, "cooldown_min": None,
    },
    "Baseline_OtherStore_Sku2": {
        "spend_cap": None, "per_sku_limit": 2, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": None, "cooldown_min": None,
    },

    # 1. Ticketing Comparison (Sequential vs. Random vs. Multi-Wave Color Checkpoints)
    "T1_Waves_Only": {
        "spend_cap": None, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "waves", "app_coupon_n": None, "cooldown_min": None,
    },
    "T2_Waves_Sku2": {
        "spend_cap": None, "per_sku_limit": 2, "total_qty_limit": None,
        "tickets": "waves", "app_coupon_n": None, "cooldown_min": None,
    },
    "T3_Cap180_Seq": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": None, "cooldown_min": None,
    },
    "T4_Cap180_Rand": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": None,
    },
    "T5_Cap180_Waves": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "waves", "app_coupon_n": None, "cooldown_min": None,
    },

    # 2. Multi-Wave Color Ticketing + Cooldown & Coupons
    "W1_Cap180_Waves_Cool30": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "waves", "app_coupon_n": None, "cooldown_min": 30.0,
    },
    "W2_Cap180_Sku3_Waves_Cool30": {
        "spend_cap": 180, "per_sku_limit": 3, "total_qty_limit": None,
        "tickets": "waves", "app_coupon_n": None, "cooldown_min": 30.0,
    },
    "W3_Cap180_Coupon1_Tot10_Waves_Cool30": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": 10,
        "tickets": "waves", "app_coupon_n": 1, "cooldown_min": 30.0,
    },
    "W4_Cap240_Waves_Cool30": {
        "spend_cap": 240, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "waves", "app_coupon_n": None, "cooldown_min": 30.0,
    },
    "W5_Cap240_Coupon1_Tot10_Waves_Cool30": {
        "spend_cap": 240, "per_sku_limit": None, "total_qty_limit": 10,
        "tickets": "waves", "app_coupon_n": 1, "cooldown_min": 30.0,
    },
}

RAM_MENUS = {
    "RAM_Menu_Waves_Core": {
        "profiles": [
            "T5_Cap180_Waves",
            "W1_Cap180_Waves_Cool30",
            "W2_Cap180_Sku3_Waves_Cool30",
            "W3_Cap180_Coupon1_Tot10_Waves_Cool30",
            "W4_Cap240_Waves_Cool30",
            "W5_Cap240_Coupon1_Tot10_Waves_Cool30",
        ],
        "weights": None,
    },
}


def apply_profile(base_cfg: dict, profile: dict) -> dict:
    cfg = dict(base_cfg)
    cfg["collusion_enabled"] = True
    cfg["ram_enabled"] = False
    cfg["desperation_max_mult"] = 2.5
    cfg["wave_times_hours"] = [3.0, 5.0, 7.0, 9.0]
    cfg["app_coupon_exempt_skus"] = ["Single"]

    if profile["cooldown_min"] is None:
        cfg["cooldown_enabled"] = False
    else:
        cfg["cooldown_enabled"] = True
        cfg["timeout_increment_minutes"] = float(profile["cooldown_min"])

    if profile["spend_cap"] is None:
        cfg["spend_cap_enabled"] = False
    else:
        cfg["spend_cap_enabled"] = True
        cfg["spend_cap_dollars"] = float(profile["spend_cap"])

    if profile["per_sku_limit"] is None:
        cfg["per_sku_qty_limit_enabled"] = False
    else:
        cfg["per_sku_qty_limit_enabled"] = True
        cfg["per_sku_qty_limit"] = int(profile["per_sku_limit"])

    if profile["total_qty_limit"] is None:
        cfg["total_qty_limit_enabled"] = False
    else:
        cfg["total_qty_limit_enabled"] = True
        cfg["total_qty_limit"] = int(profile["total_qty_limit"])

    if profile["tickets"] == "waves":
        cfg["ticket_distribution_mode"] = "waves"
        cfg["ticket_assignment"] = "sequential"
    elif profile["tickets"] == "random":
        cfg["ticket_distribution_mode"] = "random_time"
        cfg["ticket_assignment"] = "random"
    else:
        cfg["ticket_distribution_mode"] = "arrival"
        cfg["ticket_assignment"] = "sequential"

    if profile["app_coupon_n"] is None:
        cfg["app_coupon_enabled"] = False
    else:
        n_qty = int(profile["app_coupon_n"])
        cfg["app_coupon_enabled"] = True
        cfg["app_coupon_markup_mult"] = 2.0
        cfg["app_coupon_discount_pct"] = 0.50
        cfg["app_coupon_qty_n"] = n_qty
        cfg["app_coupon_max_qty_m"] = n_qty + 2

    return cfg


def evaluate_policy(base_cfg: dict, profile_names: list, weights=None, seeds: int = SEEDS) -> dict:
    agg = {}
    for s in range(seeds):
        menu_rng = np.random.default_rng(10_000 + s)
        chosen_name = str(menu_rng.choice(profile_names, p=weights))

        cfg = apply_profile(base_cfg, PROFILES[chosen_name])
        validate(cfg)
        sim = run_one(cfg, seed=s)

        # Inside evaluate_policy in validate_finalists.py:
        m = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
        total_hours = sum(a.total_time_in_store_min() for a in sim["scalpers"]) / 60.0
        total_profit = sum(getattr(a, "secondary_profit", 0.0) for a in sim["scalpers"])
        m["scalper_profit_per_hr"] = (total_profit / total_hours) if total_hours > 0 else 0.0
        m["this_store_rate"] = this_store_rate(sim["scalpers"])
        for k, v in m.items():
            agg.setdefault(k, []).append(v)

    return {k: sum(vs) / len(vs) for k, vs in agg.items()}


def main():
    base_cfg = load_config()
    results = {}

    for name in PROFILES:
        print(f"Validating {name} ({SEEDS} seeds)...")
        results[name] = evaluate_policy(base_cfg, [name], weights=None, seeds=SEEDS)

    for menu_name, spec in RAM_MENUS.items():
        print(f"Validating {menu_name} ({SEEDS} seeds)...")
        results[menu_name] = evaluate_policy(
            base_cfg, spec["profiles"], weights=spec["weights"], seeds=SEEDS
        )

    other_store_rate = max(1e-6, results["Baseline_OtherStore_Sku2"]["this_store_rate"])
    for r in results.values():
        r["vs_other_store_pct"] = 100.0 * (r["this_store_rate"] / other_store_rate)

    cols = [
        ("Fulfill", "fulfillment_mean", ".3f"),
        ("ZeroRate", "fulfillment_zero_rate", ".3f"),
        ("ScalpShare", "scalper_share", ".3f"),
        ("Scalp$/Hr", "this_store_rate", ".2f"),
        ("VsOther%", "vs_other_store_pct", ".1f"),
        ("PatExits", "patience_exits", ".2f"),
        ("FricMean", "friction_mean_min", ".1f"),
        ("FricP90", "friction_p90_min", ".1f"),
        ("Revenue", "store_revenue", ".0f"),
    ]

    header = f"{'Policy':<36}" + "".join(f"{c[0]:>10}" for c in cols)
    sep = "-" * len(header)
    print(f"\n30-Seed Validation: Other-Store Sku2 Benchmark & Multi-Wave Color Ticketing:")
    print(sep)
    print(header)
    print(sep)
    for name, r in results.items():
        row = f"{name:<36}"
        for _, key, fmt in cols:
            row += f"{r[key]:{f'>10{fmt}'}}"
        print(row)

    with open("validated_waves_30seeds.json", "w") as f:
        json.dump(results, f, indent=2)
    print("\nSaved: validated_waves_30seeds.json")


if __name__ == "__main__":
    main()