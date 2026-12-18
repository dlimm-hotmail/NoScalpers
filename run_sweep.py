"""CLI for the existing src.sweep grid schema; legacy main.py sweep also works."""
import argparse
import json
from pathlib import Path
import yaml
from src.sweep import run_sweep


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", help="Sweep YAML (optional positional form)")
    parser.add_argument("--config", default="sweep_config.yaml")
    parser.add_argument("--seeds", "--num-runs", type=int, dest="num_runs")
    parser.add_argument("--seed-start", type=int, default=0)
    parser.add_argument("--output", default="sweep_results.json")
    args = parser.parse_args()
    cfg = yaml.safe_load(Path(args.path or args.config).read_text(encoding="utf-8"))
    if args.num_runs is not None:
        cfg["num_runs"] = args.num_runs
    cfg["seed_start"] = args.seed_start
    if args.seed_start < 0:
        parser.error("seed-start must be nonnegative")
    if int(cfg.get("num_runs", 20)) < 1:
        parser.error("num_runs must be positive")
    results = run_sweep(cfg)
    Path(args.output).write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved {len(results)} policy combinations to {args.output}")


if __name__ == "__main__":
    main()
