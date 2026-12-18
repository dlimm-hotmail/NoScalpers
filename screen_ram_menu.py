import itertools
import json
from src.config import load_config, validate, MODEL_FLAGS
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate, displacement_factor

SPEND_OPTS = [180, 240, 270, None]
SKU_OPTS = [1, 2, 3, None]
TOTAL_OPTS = [2, 4, 6, None]
TICKET_OPTS = ["sequential", "random"]
COUPON_OPTS = [1, 2, None]   # N coupon units at 1.0x MSRP, or None (inactive)
SEEDS = 8


def valid_combinations():
    combos = []
    for sp, sk, tot, tk, cp in itertools.product(
        SPEND_OPTS, SKU_OPTS, TOTAL_OPTS, TICKET_OPTS, COUPON_OPTS
    ):
        # Enforce #4 rule: total_qty_limit requires #2 or #3 to be active
        if tot is not None and (sp is None and sk is None):
            continue
        combos.append({
            "spend_cap": sp,
            "per_sku_limit": sk,
            "total_qty_limit": tot,
            "tickets": tk,
            "app_coupon_n": cp,
        })
    return combos


def apply_combo(base_cfg: dict, combo: dict) -> dict:
    cfg = dict(base_cfg)
    cfg["collusion_enabled"] = True
    cfg["cooldown_enabled"] = False

    if combo["spend_cap"] is None:
        cfg["spend_cap_enabled"] = False
    else:
        cfg["spend_cap_enabled"] = True
        cfg["spend_cap_dollars"] = float(combo["spend_cap"])

    if combo["per_sku_limit"] is None:
        cfg["per_sku_qty_limit_enabled"] = False
    else:
        cfg["per_sku_qty_limit_enabled"] = True
        cfg["per_sku_qty_limit"] = int(combo["per_sku_limit"])

    if combo["total_qty_limit"] is None:
        cfg["total_qty_limit_enabled"] = False
    else:
        cfg["total_qty_limit_enabled"] = True
        cfg["total_qty_limit"] = int(combo["total_qty_limit"])

    cfg["ticket_mode"] = combo["tickets"]
    if cfg.get("physical_follower_admission", False):
        cfg["ticket_window_end"] = 8 + 50 / 60 if combo["tickets"] == "random" else 9.0

    if combo["app_coupon_n"] is None:
        cfg["app_coupon_enabled"] = False
    else:
        n_qty = int(combo["app_coupon_n"])
        cfg["app_coupon_enabled"] = True
        cfg["app_coupon_markup_mult"] = 2.0
        cfg["app_coupon_discount_pct"] = 0.50
        cfg["app_coupon_qty_n"] = n_qty
        cfg["app_coupon_max_qty_m"] = n_qty + 2

    return cfg


def screen(seed_start=100):
    base_cfg = load_config()
    base_cfg.update(dict.fromkeys(MODEL_FLAGS, True))
    combos = valid_combinations()
    print(f"Screening {len(combos)} valid combinations x {SEEDS} seeds = {len(combos) * SEEDS} runs...")

    results = []
    w_min = float(base_cfg.get("scalper_min_hourly_wage", 20.0))

    for combo in combos:
        cfg = apply_combo(base_cfg, combo)
        validate(cfg)
        agg = {}
        for s in range(seed_start, seed_start + SEEDS):
            sim = run_one(cfg, seed=s)
            m = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
            m["this_store_rate"] = this_store_rate(sim["scalpers"])
            m["displacement_factor"] = displacement_factor(cfg, m["this_store_rate"])
            per_scalper_hrs = m["scalper_hours"] / max(1, len(sim["scalpers"]))
            hourly_rate = m["scalper_profit"] / max(0.01, per_scalper_hrs)
            m["scalp_dollar_per_hr"] = hourly_rate
            m["deterrence_fail_rate"] = 1.0 if hourly_rate < w_min else 0.0
            for k, v in m.items():
                agg.setdefault(k, []).append(v)

        row = {"combo": combo}
        row.update({k: sum(vs) / len(vs) for k, vs in agg.items()})
        results.append(row)

    return results


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed-start", type=int, default=100)
    parser.add_argument("--output", default="ram_screen_366_heldout.json")
    args = parser.parse_args()
    results = screen(args.seed_start)
    with open(args.output, "w") as f:
        json.dump(results, f, indent=2)
    print(f"Saved results to {args.output}")


if __name__ == "__main__":
    main()