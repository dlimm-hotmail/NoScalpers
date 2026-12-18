from pathlib import Path
import json
import csv
import hashlib
import platform
import math
from collections import Counter
import numpy as np
from xlsxwriter import Workbook
from src.config import load_config, validate, MODEL_FLAGS
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate
from src.secondary_market import run_secondary_market

SEEDS = 30

# Table 1: Individual & Paired Countermeasure Attribution
TABLE1_PROFILES = {
    "01_Baseline_No_Limit":       (None, None, None, "none",       None, None),
    "02_OtherStore_Sku2_Seq":     (None, 2,    None, "sequential", None, None),
    "03_Random_Plus_Sku2":        (None, 2,    None, "random",     None, None),
    "04_Waves_Plus_Sku2":         (None, 2,    None, "waves",      None, None),
    "05_Sku1_Seq":                (None, 1,    None, "sequential", None, None),
    "06_TotQty2_Seq":             (None, None, 2,    "sequential", None, None),
    "07_Coupon1_Only_Seq":        (None, None, None, "sequential", 1,    None),
    "Coupon1_Max2_Seq":           (None, None, None, "sequential", 1,    None, 2),
    "08_Coupon2_Only_Seq":        (None, None, None, "sequential", 2,    None),
    "09_SpendCap270_Seq":         (270,  None, None, "sequential", None, None),
    "10_SpendCap240_Seq":         (240,  None, None, "sequential", None, None),
    "11_SpendCap180_Seq":         (180,  None, None, "sequential", None, None),
    "12_SpendCap180_Cool30_Seq":  (180,  None, None, "sequential", None, 30),
    "13_SpendCap180_Coupon1_Seq": (180,  None, None, "sequential", 1,    None),
}

# Table 2: 5-Option Operational RAM Menu (Min ZeroRate, 50% Seq / 35% Waves / 15% Rand)
MENU_OPTIONS = [
    ("M1_Cap180_Coupon1_Seq_Cd30",      (180, None, None, "sequential", 1,    30), 0.25),
    ("M2_Cap180_Sku2_Coupon1_Seq_Cd30", (180, 2,    None, "sequential", 1,    30), 0.25),
    ("M3_Cap180_Coupon1_Waves_Cd30",    (180, None, None, "waves",      1,    30), 0.20),
    ("M4_Cap180_Sku3_Waves_Cd30",       (180, 3,    None, "waves",      None, 30), 0.15),
    ("M5_Cap180_Sku2_Rand_Cd30",        (180, 2,    None, "random",     None, 30), 0.15),
]


def apply_ram_profile(base_cfg: dict, combo: tuple, profile_name=None) -> dict:
    spend_cap, per_sku, total_qty, ticket_mode, coupon_n, cooldown_min = combo[:6]
    cfg = dict(base_cfg)
    cfg["collusion_enabled"] = True
    cfg["ram_enabled"] = False
    cfg["desperation_max_mult"] = 2.5
    cfg["wave_times_hours"] = [3.0, 5.0, 7.0, 9.0]
    cfg["app_coupon_exempt_skus"] = ["Single"]
    cfg["ticket_mode"] = ticket_mode
    if cfg.get("physical_follower_admission", False):
        if ticket_mode == "sequential":
            cfg["ticket_window_end"] = 7.0 if profile_name in {MENU_OPTIONS[0][0], MENU_OPTIONS[1][0]} else 9.0
        elif ticket_mode == "random":
            cfg["ticket_window_end"] = 8.0 + 50.0 / 60.0

    cfg["spend_cap_enabled"] = spend_cap is not None
    if spend_cap is not None:
        cfg["spend_cap_dollars"] = float(spend_cap)

    cfg["per_sku_qty_limit_enabled"] = per_sku is not None
    if per_sku is not None:
        cfg["per_sku_qty_limit"] = int(per_sku)

    cfg["total_qty_limit_enabled"] = total_qty is not None
    if total_qty is not None:
        cfg["total_qty_limit"] = int(total_qty)

    if coupon_n is None:
        cfg["app_coupon_enabled"] = False
    else:
        n_qty = int(coupon_n)
        cfg["app_coupon_enabled"] = True
        cfg["app_coupon_markup_mult"] = 2.0
        cfg["app_coupon_discount_pct"] = 0.50
        cfg["app_coupon_qty_n"] = n_qty
        cfg["app_coupon_max_qty_m"] = int(combo[6]) if len(combo) > 6 else n_qty + 2

    cfg["cooldown_enabled"] = cooldown_min is not None
    if cooldown_min is not None:
        cfg["timeout_increment_minutes"] = float(cooldown_min)

    return cfg


def eval_30_seeds(base_cfg: dict, menu_items: list, raw_records=None, policy=None, seed_start=0) -> dict:
    names = [m[0] for m in menu_items]
    combos = {m[0]: m[1] for m in menu_items}
    weights = [m[2] for m in menu_items]

    agg = {}
    for s in range(seed_start, seed_start + SEEDS):
        pick_rng = np.random.default_rng(50_000 + s)
        chosen = str(pick_rng.choice(names, p=weights))
        cfg = apply_ram_profile(base_cfg, combos[chosen], chosen)
        validate(cfg)

        sim = run_one(cfg, seed=s)
        # Ensure secondary market runs so net dollar profit/hr is populated
        
        m = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
        m["units_per_hr"] = this_store_rate(sim["scalpers"])

        sec = run_secondary_market(sim["scalpers"], sim["consumers"], cfg)
        total_profit = float(sec["secondary_profit"])
        total_hours = sum(a.labor_minutes() for a in sim["scalpers"]) / 60.0
        m["scalp_dollar_per_hr"] = (total_profit / total_hours) if total_hours > 0 else 0.0
        legacy_hours = m["legacy_scalper_hours"]
        m["legacy_scalp_dollar_per_hr"] = total_profit / legacy_hours if legacy_hours else 0.0
        m["legacy_units_per_hr"] = sum(a.total_units() for a in sim["scalpers"]) / legacy_hours if legacy_hours else 0.0
        n_consumers = len(sim["consumers"])
        n_sentries = sum(1 for a in sim["scalpers"] if not getattr(a, "is_tumor", False))
        n_tumors = sum(1 for a in sim["scalpers"] if getattr(a, "is_tumor", False))
        m["n_consumers"] = float(n_consumers)
        m["n_sentries"] = float(n_sentries)
        m["n_tumors"] = float(n_tumors)
        m["n_scalpers"] = float(n_sentries + n_tumors)
        m["p_below_15"] = float(m["scalp_dollar_per_hr"] < 15.0)
        m.update({"followers_" + key: value for key, value in sim["followers"].items()})

        if raw_records is not None:
            raw_records.append({"policy": policy or names[0], "seed": s,
                                "selected_menu_option": chosen, "config": cfg,
                                "metrics": dict(m), "secondary_market": sec,
                                "queue_buildup": sim["queue_buildup"],
                                "labor": [{"id": a.agent_id, "role": "follower" if getattr(a, "is_tumor", False) else "sentry",
                                           "arrival": a.physical_arrival, "departure": a.departure_time,
                                           "hours": a.labor_minutes() / 60, "profit": a.secondary_profit}
                                          for a in sim["scalpers"]]})
        for k, v in m.items():
            agg.setdefault(k, []).append(v)

    return summarize(agg)


def t_critical_95(df):
    """Two-sided Student t critical value for integer degrees of freedom.

    Integrate the transformed t density analytically via the cosine-power
    recurrence, avoiding a new SciPy dependency for this reporting script.
    """
    def integral(angle):
        power = df - 1
        even, odd = angle, math.sin(angle)
        for exponent in range(2, power + 1):
            term = math.sin(angle) * math.cos(angle) ** (exponent - 1)
            if exponent % 2:
                odd = (term + (exponent - 1) * odd) / exponent
            else:
                even = (term + (exponent - 1) * even) / exponent
        return odd if power % 2 else even

    target = 0.95 * integral(math.pi / 2)
    low, high = 0.0, math.pi / 2
    for _ in range(60):
        mid = (low + high) / 2
        if integral(mid) < target:
            low = mid
        else:
            high = mid
    return math.sqrt(df) * math.tan((low + high) / 2)


def summarize(agg):
    result = {}
    for key, values in agg.items():
        values = np.asarray(values, dtype=float)
        n = len(values)
        mean = float(values.mean())
        se = float(values.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
        half = t_critical_95(n - 1) * se if n > 1 else 0.0
        result[key] = mean
        result[key + "_se"] = se
        result[key + "_ci95"] = [mean - half, mean + half]
    return result


def weighted_menu(raw):
    """Form a weighted option conditional expectation within each common seed."""
    weights = {name: weight for name, _, weight in MENU_OPTIONS}
    by_seed = {}
    for run in raw:
        if run["policy"] in weights:
            by_seed.setdefault(run["seed"], {})[run["policy"]] = run["metrics"]
    agg = {}
    for options in by_seed.values():
        if set(options) != set(weights):
            raise ValueError("Each seed must contain every RAM option")
        for metric in options[next(iter(weights))]:
            agg.setdefault(metric, []).append(sum(weights[name] * options[name][metric] for name in weights))
    return summarize(agg), agg


def add_vs_other_ci(summary, numerators, denominators):
    """Paired delta-method t interval for the ratio of two sample means."""
    x, y = np.asarray(numerators, dtype=float), np.asarray(denominators, dtype=float)
    mean_y = float(y.mean())
    ratio = float(x.mean()) / max(1e-6, mean_y)
    summary["vs_other_pct"] = 100 * ratio
    linearized = 100 * (x - ratio * y) / max(1e-6, mean_y)
    se = float(linearized.std(ddof=1) / math.sqrt(len(x))) if len(x) > 1 else 0.0
    half = t_critical_95(len(x) - 1) * se if len(x) > 1 else 0.0
    summary["vs_other_pct_se"] = se
    summary["vs_other_pct_ci95"] = [100 * ratio - half, 100 * ratio + half]


COLUMNS = [
    ("Cons", "n_consumers", ".1f"),
    ("Sent", "n_sentries", ".1f"),
    ("Tumr", "n_tumors", ".1f"),
    ("Scalp", "n_scalpers", ".1f"),
    ("Fulfill", "fulfillment_mean", ".3f"),
    ("ZeroRate", "fulfillment_zero_rate", ".3f"),
    ("ScalpShare", "scalper_share", ".3f"),
    ("Units/Hr", "units_per_hr", ".2f"),
    ("Scalp$/Hr", "scalp_dollar_per_hr", ".2f"),
    ("VsOther%", "vs_other_pct", ".1f"),
    ("P(<15)", "p_below_15", ".3f"),
    ("Revenue", "store_revenue", ".0f"),
]


def print_table(title: str, rows: dict, other_units_hr: float, other_dollar_hr: float):
    header = f"{'Policy / Menu Option':<34}" + "".join(f"{c[0]:>10}" for c in COLUMNS)
    sep = "-" * len(header)
    print(f"\n{title}")
    print(sep)
    print(header)
    print(sep)
    for label, m in rows.items():
        m["vs_other_pct"] = 100.0 * (m["scalp_dollar_per_hr"] / max(1e-6, other_dollar_hr))
        line = f"{label:<34}" + "".join(f"{m[k]:{f'>10{fmt}'}}" for _, k, fmt in COLUMNS)
        print(line)
    print(sep)


REPORT_COLUMNS = [c for c in COLUMNS if c[1] not in {"n_consumers", "n_sentries"}]


def export_reports(table1, table2, raw, base_cfg, seed_start=0):
    from src.queue_telemetry import export_queue_artifacts
    metadata = {
        "seeds": list(range(seed_start, seed_start + SEEDS)), "fee_rate": base_cfg.get("fee_rate", 0.13),
        "python_version": platform.python_version(), "numpy_version": np.__version__,
        "rng": "numpy PCG64; run seed plus independent collector stream; menu seed 50000 + run seed",
        "vs_other_definition": "100 * mean Scalp$/Hr / OtherStore mean Scalp$/Hr (100 = parity)",
        "fulfillment_definition": "Primary retail fulfillment; secondary acquisitions tracked separately",
        "profit_definition": "Realized sales: ask * (1 - fee_rate) - actual unit cost; unsold stock excluded",
        "hours_definition": "Wall-clock departure minus physical arrival; legacy recorded service/wait/cooldown retained",
        "ci_definition": "95% paired-seed Student t intervals; ratio index uses paired delta method",
        "flags": {key: base_cfg.get(key, False) for key in MODEL_FLAGS},
        "menu_probabilities": {name: weight for name, _, weight in MENU_OPTIONS},
        "menu_realized_counts": dict(Counter(r["selected_menu_option"] for r in raw
                                              if r["policy"] == "COMBINED_RAM_MENU")),
        "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted([*Path(__file__).parent.joinpath("src").glob("*.py"),
                                           Path(__file__), Path(__file__).parent / "config/base.yaml"])},
    }
    Path("presentation_tables_30seeds.json").write_text(json.dumps(
        {"table1": table1, "table2": table2, "metadata": metadata}, indent=2), encoding="utf-8")
    Path("presentation_raw_30seeds.json").write_text(json.dumps(
        {"metadata": metadata, "runs": raw}, indent=2), encoding="utf-8")
    with Path("presentation_raw_30seeds.csv").open("w", newline="", encoding="utf-8") as f:
        fields = ["policy", "seed", "selected_menu_option", *raw[0]["metrics"]]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in raw:
            writer.writerow({k: r[k] for k in fields[:3]} | r["metrics"])
    md = ["# Reproducible 30-seed policy comparisons", "",
          f"Seeds {seed_start}-{seed_start + SEEDS - 1}. vs Other% is the dollar/hour index (OtherStore = 100%).",
          "Fulfill, ZeroRate, and ScalpShare describe primary retail allocation.", ""]
    tex = []
    def escape(text):
        return text.replace("_", r"\_").replace("%", r"\%").replace("$", r"\$").replace("&", r"\&")
    for title, table in (("Table 1: Individual attribution", table1),
                         ("Table 2: Operational RAM menu", table2)):
        md += ["## " + title, "", "| Policy | " + " | ".join(c[0] for c in REPORT_COLUMNS) + " |",
               "|---|" + "---:|" * len(REPORT_COLUMNS)]
        tex += [r"\begin{table}[ht]", r"\centering", r"\caption{" + title + "}",
                r"\begin{tabular}{l" + "r" * len(REPORT_COLUMNS) + "}", r"\hline",
                "Policy & " + " & ".join(escape(c[0]) for c in REPORT_COLUMNS) + r" \\", r"\hline"]
        for name, metrics in table.items():
            values = [format(metrics[key], spec) + " [" + ", ".join(format(v, spec) for v in metrics[key+"_ci95"]) + "]"
                      for _, key, spec in REPORT_COLUMNS]
            md.append("| " + " | ".join([name, *values]) + " |")
            tex.append(" & ".join([escape(name), *values]) + r" \\")
        md.append("")
        tex += [r"\hline", r"\end{tabular}", r"\end{table}", ""]
    Path("presentation_tables_30seeds.md").write_text("\n".join(md), encoding="utf-8")
    Path("presentation_tables_30seeds.tex").write_text("\n".join(tex), encoding="utf-8")
    print("\n".join(md))
    print("\n".join(tex))
    baseline = next(r for r in raw if r["policy"] == "01_Baseline_No_Limit" and r["seed"] == seed_start)
    export_queue_artifacts(baseline["queue_buildup"])


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed-start", type=int, default=0)
    parser.add_argument("--skip-xlsx", action="store_true")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    if args.seed_start < 0:
        parser.error("seed-start must be nonnegative")
    base_cfg = load_config()
    base_cfg.update(dict.fromkeys(MODEL_FLAGS, True))

    raw_records = []
    t1_results = {}
    for label, combo in TABLE1_PROFILES.items():
        print(f"Table 1 -> {label} ({SEEDS} seeds)...")
        t1_results[label] = eval_30_seeds(base_cfg, [(label, combo, 1.0)], raw_records, label, args.seed_start)

    other_u = t1_results["02_OtherStore_Sku2_Seq"]["units_per_hr"]
    other_d = t1_results["02_OtherStore_Sku2_Seq"]["scalp_dollar_per_hr"]

    t2_results = {}
    for label, combo, w in MENU_OPTIONS:
        print(f"Table 2 Component -> {label} ({SEEDS} seeds)...")
        t2_results[f"{label} ({int(w*100)}%)"] = eval_30_seeds(base_cfg, [(label, combo, 1.0)], raw_records, label, args.seed_start)

    print(f"Table 2 Combined RAM Menu ({SEEDS} seeds)...")
    t2_results["COMBINED_RAM_MENU (50% Seq / 35% Wv / 15% Rd)"] = eval_30_seeds(base_cfg, MENU_OPTIONS, raw_records, "COMBINED_RAM_MENU", args.seed_start)

    exact, exact_agg = weighted_menu(raw_records)
    t2_results = {"EXACT_CRN_WEIGHTED_MENU": exact, **t2_results}
    denominator = [r["metrics"]["scalp_dollar_per_hr"] for r in raw_records if r["policy"] == "02_OtherStore_Sku2_Seq"]
    for name, summary in list(t1_results.items()) + list(t2_results.items()):
        if name == "EXACT_CRN_WEIGHTED_MENU":
            numerator = exact_agg["scalp_dollar_per_hr"]
        else:
            policy = name.split(" (")[0]
            numerator = [r["metrics"]["scalp_dollar_per_hr"] for r in raw_records if r["policy"] == policy]
        add_vs_other_ci(summary, numerator, denominator)

    tables = []
    for sheet_name, title, results in (
        ("Countermeasure Attribution", f"TABLE 1: COUNTERMEASURE ATTRIBUTION & BEST-CASE STACKS ({SEEDS} SEEDS)", t1_results),
        ("Operational RAM Menu", f"TABLE 2: OPERATIONAL RAM MENU (<= 50% RANDOM/WAVE TICKETING, {SEEDS} SEEDS)", t2_results),
    ):
        print_table(title, results, other_u, other_d)
        tables.append({
            "sheet": sheet_name,
            "title": title,
            "rows": [["Policy / Menu Option", *(label for label, _, _ in COLUMNS)]]
                    + [[label, *(metrics[key] for _, key, _ in COLUMNS)]
                       for label, metrics in results.items()],
        })

    import os
    output_dir = Path(args.output_dir or f"presentation_updated_seeds_{args.seed_start}_{args.seed_start+SEEDS-1}")
    output_dir.mkdir(parents=True, exist_ok=True)
    original_dir = Path.cwd()
    try:
        os.chdir(output_dir)
        export_reports(t1_results, t2_results, raw_records, base_cfg, args.seed_start)
    finally:
        os.chdir(original_dir)
    if args.skip_xlsx:
        return
    output = output_dir / f"presentation_tables_{SEEDS}seeds.xlsx"
    with Workbook(output) as workbook:
        title_format = workbook.add_format({"bold": True})
        header_format = workbook.add_format({"bold": True, "bg_color": "#16354A",
                                             "font_color": "#FFFFFF"})
        for table in tables:
            sheet = workbook.add_worksheet(table["sheet"])
            sheet.merge_range(0, 0, 0, len(COLUMNS), table["title"], title_format)
            sheet.write_row(1, 0, table["rows"][0], header_format)
            sheet.set_column(0, 0, 48)
            for index, (_, _, spec) in enumerate(COLUMNS, start=1):
                decimals = int(spec[1:-1])
                pattern = "0." + "0" * decimals if decimals else "0"
                sheet.set_column(index, index, 13, workbook.add_format({"num_format": pattern}))
            for index, row in enumerate(table["rows"][1:], start=2):
                sheet.write_row(index, 0, row)
    print(f"\nSaved: {output.resolve()}")



if __name__ == "__main__":
    main()
