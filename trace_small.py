# trace_small.py
from src.config import load_config, validate
from src.simulation import run_one

cfg = load_config()
# Shrink scope: 1-hour window (8am-9am) with 30-min slots = ~2-4 agents total
cfg["lineup_start_hour"] = 8
cfg["store_close_hour"] = 9
cfg["lineup_interval_minutes"] = 30
cfg["sku_supply"] = {"ETB": 5, "Tin": 5, "Bundle": 5, "UPC": 3, "Single": 10}
cfg["collusion_enabled"] = False
cfg["debug_service_order"] = True
cfg["debug_purchase_log"] = True

validate(cfg)
res = run_one(cfg, seed=0)

print("\n=== END OF RUN ===")
print("Final clock:", res["final_clock"])
for a in res["consumers"] + res["scalpers"]:
    print(f"  {a.agent_id:<12} arr={a.arrival_time:.2f} enter={a.enter_time:.1f} "
          f"turns={a.turns_completed} exited={a.exited} "
          f"desired={a.desired} bought={a.items_purchased}")