import json
from src.config import load_config, validate
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate, displacement_factor

SCENARIOS = [
    "S1_no_limit",
    "S2_timeout",
    "S3_cap",
    "S4_collusion_no_limit",
    "S5_collusion_timeout",
    "S6_collusion_cap",
    "S7_lottery_no_limit",
    "S8_lottery_timeout",
    "S9_lottery_cap",
    "S10_lottery_collusion_timeout",
    "T_cap_only",
    "T_cooldown_only",
    "T_per_sku_only",
    "T_total_only",
    "S11_ram_menu",
]

SEEDS = 30


def run_scenario(path: str, seeds: int = SEEDS) -> dict:
    cfg = load_config(path)
    validate(cfg)
    agg = {}
    w_min = float(cfg.get("scalper_min_hourly_wage", 20.0))
    lam = float(cfg.get("scalper_risk_aversion", 0.005))

    for s in range(seeds):
        sim = run_one(cfg, seed=s)
        m = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
        m["this_store_rate"] = this_store_rate(sim["scalpers"])
        m["displacement_factor"] = displacement_factor(cfg, m["this_store_rate"])
        hourly_rate = m["scalper_profit"] / max(0.01, m["scalper_hours"] / max(1, len(sim["scalpers"])))
        m["deterrence_fail_rate"] = 1.0 if hourly_rate < w_min else 0.0
        for k, v in m.items():
            agg.setdefault(k, []).append(v)

    out = {k: sum(v) / len(v) for k, v in agg.items()}
    profits = agg.get("scalper_profit", [0.0])
    mean_p = out["scalper_profit"]
    var_p = sum((p - mean_p) ** 2 for p in profits) / max(1, len(profits))
    out["scalper_ce_utility"] = mean_p - 0.5 * lam * var_p
    return out


def main():
    results = {}
    for name in SCENARIOS:
        path = f"config/scenarios/{name}.yaml"
        print(f"Running {name}...")
        results[name] = run_scenario(path)

    # Print formatted table
    cols = [
        ("Collectors", "collectors_joined", ".3f"),
        ("Scalpers", "scalpers_joined", ".3f"),
        ("Scalper Share", "scalper_share", ".3f"),
        ("Profit/scalper", "scalper_profit", ".2f"),
        ("Fulfill Mean", "fulfillment_mean", ".3f"),
        ("Fulfill p90", "fulfillment_p90", ".3f"),
        ("Zero Rate", "fulfillment_zero_rate", ".3f"),
        ("Friction p90", "friction_p90_min", ".0f"),
        ("Patience Exits", "patience_exits", ".0f"),
        ("Scalper Rate", "this_store_rate", ".2f"),
        ("Displacement", "displacement_factor", ".3f"),
        ("Deter Fail", "deterrence_fail_rate", ".3f"),
        ("CE Utility", "scalper_ce_utility", ".2f"),
    ]

    header = f"{'Scenario':<28}" + "".join(f"{c[0]:>14}" for c in cols)
    sep = "-" * len(header)
    print(f"\nAll table values are averages across {SEEDS} runs per scenario.")
    print(sep)
    print(header)
    print(sep)

    for name in SCENARIOS:
        r = results[name]
        row = f"{name:<28}"
        for _, key, fmt in cols:
            spec = f">14{fmt}"          # e.g. ">14.3f"
            row += f"{r[key]:{spec}}"
        print(row)

    # for name in SCENARIOS:
    #    path = f"config/scenarios/{name}.yaml"
    #    print(f"Running {name}...")
    #    cfg = load_config(path)
    #    print("   enabled axes:",
    #        {k: cfg.get(k) for k in
    #        ["spend_cap_enabled","per_sku_qty_limit_enabled",
    #         "total_qty_limit_enabled","cooldown_enabled",
    #         "collusion_enabled","ticket_distribution_mode"]})
    #    results[name] = run_scenario(path)

    # Save raw JSON for further analysis
    with open("grid_results.json", "w") as f:
        json.dump(results, f, indent=2)
    print("\nSaved: grid_results.json")

    # Quick Pareto print
    print("\nPareto frontier (average scalper share vs average fulfillment):")
    pairs = [(results[n]["scalper_share"], results[n]["fulfillment_mean"], n)
             for n in SCENARIOS]
    pairs.sort(key=lambda x: x[0])
    best_fulfill = -1
    for share, fulfill, name in pairs:
        if fulfill > best_fulfill:
            print(f"  {name:<28} avg_share={share:.3f}  avg_fulfill={fulfill:.3f}")
            best_fulfill = fulfill


if __name__ == "__main__":
    main()
