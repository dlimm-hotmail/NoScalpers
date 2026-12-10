"""Re-run saved seeds, reconcile summaries, and check source fingerprints."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from src.simulation import run_one
from src.metrics import compute_metrics
from src.scalper_network import this_store_rate


def main():
    raw = json.loads(Path("presentation_raw_30seeds.json").read_text())
    tables = json.loads(Path("presentation_tables_30seeds.json").read_text())
    for path, expected in raw["metadata"]["source_sha256"].items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected, path
    grouped = defaultdict(list)
    for record in raw["runs"]:
        cfg, seed = record["config"], record["seed"]
        sim = run_one(cfg, seed)
        assert sim["secondary_market"] == record["secondary_market"], (record["policy"], seed)
        assert sim["queue_buildup"] == record["queue_buildup"]
        actual = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
        actual["units_per_hr"] = this_store_rate(sim["scalpers"])
        hours = sum(a.total_time_in_store_min() for a in sim["scalpers"]) / 60
        actual["scalp_dollar_per_hr"] = sim["secondary_market"]["secondary_profit"] / hours if hours else 0
        for key, value in actual.items():
            assert value == record["metrics"][key], (record["policy"], seed, key)
        grouped[record["policy"]].append(record)
    assert len(grouped) == 20 and len(raw["runs"]) == 600
    baseline = tables["table1"]["02_OtherStore_Sku2_Seq"]["scalp_dollar_per_hr"]
    for table in (tables["table1"], tables["table2"]):
        for label, summary in table.items():
            policy = label.split(" (")[0]
            records = grouped[policy]
            assert sorted(r["seed"] for r in records) == list(range(30))
            for key in records[0]["metrics"]:
                mean = sum(r["metrics"][key] for r in records) / 30
                assert mean == summary[key], (policy, key)
            assert summary["vs_other_pct"] == 100 * (summary["scalp_dollar_per_hr"] / baseline)
    result = {"runs_replayed": 600, "policies": 20, "seeds_per_policy": 30,
              "source_hashes_match": True, "all_trades_and_queues_match": True,
              "raw_metrics_and_summary_means_match": True,
              "menu_realized_counts": raw["metadata"]["menu_realized_counts"]}
    Path("reproducibility_verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
