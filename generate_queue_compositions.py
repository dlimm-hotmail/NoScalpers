"""Plot each scenario's mean queue counts at 10-minute timestamps over 30 seeds.

Reads saved simulation histories, so no Monte Carlo rerun is necessary.
Counts are queue occupancy snapshots, not new arrivals within each interval.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.queue_telemetry import STATES


def average_queue(runs):
    """Give every seed equal weight, including its zero-count observations."""
    seeds = [run["seed"] for run in runs]
    if sorted(seeds) != list(range(30)):
        raise ValueError("Each scenario must contain seeds 0-29 exactly once")
    expected_hours = [slot / 6 for slot in range(6, 55)]
    for run in runs:
        if [row["hour"] for row in run["queue_buildup"]] != expected_hours:
            raise ValueError(f"Seed {run['seed']} must contain all 49 ten-minute snapshots")
    rows = []
    for i, hour in enumerate(expected_hours):
        slot = i + 6
        row = {"hour": hour, "time": f"{slot // 6:02d}:{slot % 6 * 10:02d}",
               "n_seeds": len(runs)}
        for state in STATES:
            row[state] = math.fsum(run["queue_buildup"][i][state] for run in runs) / len(runs)
        row["total_positions"] = math.fsum(row[state] for state in STATES)
        row["physical_people"] = row["total_positions"] - row["Parasite_Shadow"]
        rows.append(row)
    return rows


def plot_average(policy, rows, path, ymax, ticket_modes=()):
    fig, ax = plt.subplots(figsize=(12, 6.8), layout="constrained")
    x = np.array([row["hour"] for row in rows])
    bottom = np.zeros(len(rows))
    colors = ["#b95732", "#d1d1d1", "#30343b", "#7856a6", "#3e91aa", "#dfbd59"]
    labels = ["Scalper sentry", "Parasite shadow (reserved spot)", "Parasite corporeal",
              "Hardcore collector", "Enthusiast collector", "Budget collector"]
    for state, color, label in zip(STATES, colors, labels):
        heights = np.array([row[state] for row in rows])
        ax.bar(x, heights, bottom=bottom, width=0.145, color=color,
               hatch="////" if state == "Parasite_Shadow" else None,
               edgecolor="#777777" if state == "Parasite_Shadow" else color,
               linewidth=0, label=label, zorder=3)
        bottom += heights
    if set(ticket_modes) == {"waves"}:
        for hour in (3, 5, 7, 9):
            ax.axvline(hour, color="#666666", linestyle="--", linewidth=0.8, zorder=2)
    else:
        ax.axvspan(8.5, 9.08, color="#30343b", alpha=0.06, zorder=0)
        ax.axvline(8.5, color="#666666", linestyle="--", linewidth=1, zorder=2)
    ax.set(xlim=(0.85, 9.15), ylim=(0, ymax),
           xlabel="Queue snapshot time (one bar every 10 minutes)",
           ylabel="Average queue count (people / reserved spots)",
           title=f"{policy.replace('_', ' ')}\nMean queue composition across 30 seeds (0-29)")
    ax.set_xticks(range(1, 10), [f"{h}:00 AM" for h in range(1, 10)])
    ax.set_xticks(x, minor=True)
    ax.tick_params(axis="x", which="minor", length=2)
    ax.grid(axis="y", color="#e4e4e4", linewidth=0.7, zorder=0)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="upper left", ncol=2, frameon=False, fontsize=9)
    fig.savefig(path, dpi=180)
    plt.close(fig)


def generate(source="presentation_raw_30seeds.json", output_dir="queue_compositions"):
    source, output_dir = Path(source), Path(output_dir)
    payload = json.loads(source.read_text(encoding="utf-8"))
    groups = defaultdict(list)
    for run in payload["runs"]:
        # Combined menu stays one scenario, averaging its 30 sampled policies.
        groups[run["policy"]].append(run)
    if not groups:
        raise ValueError("No simulation runs found")
    averages = {policy: average_queue(runs) for policy, runs in groups.items()}
    ymax = max(10, math.ceil(max(row["total_positions"] for rows in averages.values()
                               for row in rows) / 10) * 10 + 10)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "source": str(source), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "statistic": "Arithmetic mean queue occupancy by category at each timestamp; not interval arrivals",
        "seeds": list(range(30)), "interval_minutes": 10, "snapshots_per_scenario": 49,
        "start": "01:00", "end": "09:00", "states": list(STATES),
        "shadow_definition": "Reserved queue spots; excluded from physical_people",
        "shared_y_axis_max": ymax, "scenarios": [],
    }
    filenames = set()
    for policy, rows in averages.items():
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", policy).strip("_")
        stem = f"queue_composition_{slug}_30seed_mean_1am_9am"
        if stem in filenames:
            raise ValueError(f"Scenario filename collision: {policy}")
        filenames.add(stem)
        png = output_dir / f"{stem}.png"
        ticket_modes = sorted({run["config"].get("ticket_mode", "none") for run in groups[policy]})
        plot_average(policy, rows, png, ymax, ticket_modes)
        with (output_dir / f"{stem}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        (output_dir / f"{stem}.json").write_text(json.dumps(
            {"scenario": policy, "seeds": manifest["seeds"], "statistic": manifest["statistic"],
             "rows": rows}, indent=2), encoding="utf-8")
        manifest["scenarios"].append({"scenario": policy, "ticket_modes": ticket_modes, "figure": png.name,
                                      "csv": f"{stem}.csv", "json": f"{stem}.json"})
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved {len(averages)} scenario figures, each averaging 30 seeds at 49 timestamps, to {output_dir}")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="presentation_raw_30seeds.json")
    parser.add_argument("--output-dir", default="queue_compositions")
    args = parser.parse_args()
    generate(args.input, args.output_dir)
