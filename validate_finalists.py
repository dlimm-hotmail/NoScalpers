import json
import numpy as np
from src.config import load_config, validate
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate, displacement_factor

SEEDS = 30

PROFILES = {
    # 0. Unprotected Baseline
    "Baseline_No_Limit": {
        "spend_cap": None, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": None, "cooldown_min": None,
    },

    # 1. Sequential vs. Random Head-to-Head Pairs (for Presentation A/B Slide)
    "AB_Cap180_Seq": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": None, "cooldown_min": None,
    },
    "AB_Cap180_Rand": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": None,
    },
    "AB_Cap180_Coupon1_Seq": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": 1, "cooldown_min": None,
    },
    "AB_Cap180_Coupon1_Rand": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": 1, "cooldown_min": None,
    },
    "AB_Coupon1_Only_Seq": {
        "spend_cap": None, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "sequential", "app_coupon_n": 1, "cooldown_min": None,
    },
    "AB_Coupon1_Only_Rand": {
        "spend_cap": None, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": 1, "cooldown_min": None,
    },

    # 2. Other Pareto Finalists (No Cooldown)
    "P1_Cap270_Rand": {
        "spend_cap": 270, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": None,
    },
    "P2_Cap240_Rand": {
        "spend_cap": 240, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": None,
    },
    "P4_Cap180_Sku3_Rand": {
        "spend_cap": 180, "per_sku_limit": 3, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": None,
    },
    "P6_Cap180_Coupon2_Rand": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": 2, "cooldown_min": None,
    },
    "P7_Cap240_Coupon1_Rand": {
        "spend_cap": 240, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": 1, "cooldown_min": None,
    },

    # 3. 30-Minute Progressive Cooldown Variants
    "C1_Cap180_Rand_Cool30": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": 30.0,
    },
    "C2_Cap180_Sku3_Rand_Cool30": {
        "spend_cap": 180, "per_sku_limit": 3, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": 30.0,
    },
    "C3_Cap240_Rand_Cool30": {
        "spend_cap": 240, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": None, "cooldown_min": 30.0,
    },
    "C4_Cap180_Coupon1_Rand_Cool30": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": None,
        "tickets": "random", "app_coupon_n": 1, "cooldown_min": 30.0,
    },
    "C5_Cap180_Coupon1_Tot10_Rand_Cool30": {
        "spend_cap": 180, "per_sku_limit": None, "total_qty_limit": 10,
        "tickets": "random", "app_coupon_n": 1, "cooldown_min": 30.0,
    },
}

RAM_MENUS = {
    "RAM_Menu_NoCooldown": {
        "profiles": ["P1_Cap270_Rand", "P2_Cap240_Rand", "AB_Cap180_Rand",
                     "P4_Cap180_Sku3_Rand", "AB_Cap180_Coupon1_Rand",
                     "P6_Cap180_Coupon2_Rand", "P7_Cap240_Coupon1_Rand",
                     "AB_Coupon1_Only_Rand"],
        "weights": None,
    },
    "RAM_Menu_WithCool30": {
        "profiles": ["P2_Cap240_Rand", "AB_Cap180_Rand", "AB_Cap180_Coupon1_Rand",
                     "C1_Cap180_Rand_Cool30", "C2_Cap180_Sku3_Rand_Cool30",
                     "C3_Cap240_Rand_Cool30", "C4_Cap180_Coupon1_Rand_Cool30"],
        "weights": None,
    },
}


def apply_profile(base_cfg: dict, profile: dict) -> dict:
    cfg = dict(base_cfg)
    cfg["collusion_enabled"] = True
    cfg["ram_enabled"] = False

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

    if profile["tickets"] == "random":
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
    w_min = float(base_cfg.get("scalper_min_hourly_wage", 20.0))
    lam = float(base_cfg.get("scalper_risk_aversion", 0.005))
    agg = {}

    for s in range(seeds):
        menu_rng = np.random.default_rng(10_000 + s)
        chosen_name = str(menu_rng.choice(profile_names, p=weights))

        cfg = apply_profile(base_cfg, PROFILES[chosen_name])
        validate(cfg)
        sim = run_one(cfg, seed=s)

        m = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
        m["this_store_rate"] = this_store_rate(sim["scalpers"])
        m["displacement_factor"] = displacement_factor(cfg, m["this_store_rate"])
        m["deterrence_fail_rate"] = 1.0 if m["this_store_rate"] < w_min else 0.0

        for k, v in m.items():
            agg.setdefault(k, []).append(v)

    out = {k: sum(vs) / len(vs) for k, vs in agg.items()}
    profits = agg.get("scalper_profit", [0.0])
    mean_p = out["scalper_profit"]
    var_p = sum((p - mean_p) ** 2 for p in profits) / max(1, len(profits))
    out["scalper_ce_utility"] = mean_p - 0.5 * lam * var_p
    return out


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

    cols = [
        ("Fulfill", "fulfillment_mean", ".3f"),
        ("ZeroRate", "fulfillment_zero_rate", ".3f"),
        ("ScalpShare", "scalper_share", ".3f"),
        ("Scalp$/Hr", "this_store_rate", ".2f"),
        ("PatExits", "patience_exits", ".2f"),
        ("FricMean", "friction_mean_min", ".1f"),
        ("FricP90", "friction_p90_min", ".1f"),
        ("Revenue", "store_revenue", ".0f"),
    ]

    header = f"{'Policy':<30}" + "".join(f"{c[0]:>11}" for c in cols)
    sep = "-" * len(header)
    print(f"\n30-Seed Validation: Sequential vs. Random & 30-Min Cooldown:")
    print(sep)
    print(header)
    print(sep)
    for name, r in results.items():
        row = f"{name:<30}"
        for _, key, fmt in cols:
            row += f"{r[key]:{f'>11{fmt}'}}"
        print(row)

    with open("validated_cooldown_30seeds.json", "w") as f:
        json.dump(results, f, indent=2)
    print("\nSaved: validated_cooldown_30seeds.json")


if __name__ == "__main__":
    main()