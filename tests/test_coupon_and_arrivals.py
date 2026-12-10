import numpy as np
from src.config import load_config
from src.mechanisms import next_unit_price_and_limit
from src.simulation import run_one, _sample_line
from src.types import Agent
from src.ram import _apply_app_coupon


def test_coupon1_max2_blocks_third_unit_on_actual_reentry(monkeypatch):
    agent = Agent("verified-id", "consumer", party_size=2, budget=1000, consumer_type="hardcore",
                  priority=["ETB"], desired={"ETB": 3},
                  desperation_price={"ETB": 500}, arrival_time=2, effective_arrival=2)
    monkeypatch.setattr("src.simulation._sample_line", lambda *args: [agent])
    cfg = load_config()
    cfg.update(app_coupon_enabled=True, app_coupon_qty_n=1, app_coupon_max_qty_m=2,
               ticket_mode="sequential", app_coupon_markup_mult=2,
               app_coupon_discount_pct=0.5, per_sku_qty_limit_enabled=True,
               per_sku_qty_limit=1)
    run_one(cfg, 0)
    assert agent.turns_completed == 2
    assert agent.items_purchased["ETB"] == 2
    assert agent.unit_costs_by_sku["ETB"] == [59.99, 119.98]
    assert next_unit_price_and_limit(agent, "ETB", 59.99, cfg)[1] == 0


def test_coupon_defaults_and_hard_ceiling_below_coupon_tier():
    agent = Agent("id", "consumer", desperation_price={"ETB": 500})
    cfg = {"app_coupon_enabled": True, "app_coupon_qty_n": 2}
    agent.items_purchased["ETB"] = 3
    assert next_unit_price_and_limit(agent, "ETB", 60, cfg)[1] == 1
    cfg["app_coupon_max_qty_m"] = 1
    agent.items_purchased.clear()
    assert next_unit_price_and_limit(agent, "ETB", 60, cfg)[1] == 1
    _apply_app_coupon(np.random.default_rng(1), cfg, {"qty_n": 2})
    assert cfg["app_coupon_max_qty_m"] == 4


def test_collectors_independent_of_scalper_mobilization():
    cfg = load_config()
    def collectors(prob):
        cfg["scalper_mobilize_prob"] = prob
        return [(a.arrival_time, a.consumer_type, a.budget, a.desired) for a in
                _sample_line(cfg, np.random.default_rng(7), {k: 100 for k in cfg["sku_prices"]})
                if a.agent_type == "consumer"]
    assert collectors(0) == collectors(1)


def test_queue_transition_conservation_and_seed_reproducibility():
    cfg = load_config()
    a, b = run_one(cfg, 0), run_one(cfg, 0)
    assert a["queue_buildup"] == b["queue_buildup"]
    assert a["secondary_market"] == b["secondary_market"]
    assert a["service_order"] == b["service_order"]
    rows = a["queue_buildup"]
    assert len(rows) == 49
    assert rows[-1]["Parasite_Shadow"] == 0
    assert rows[-1]["Parasite_Corporeal"] > 0
    for row in rows:
        if row["hour"] < 8.5:
            assert row["Parasite_Corporeal"] == 0
    cohorts = [r["Parasite_Shadow"] + r["Parasite_Corporeal"] for r in rows if r["hour"] >= 4]
    assert len(set(cohorts)) == 1
    order = a["service_order"]
    for sentry in a["scalpers"]:
        if not getattr(sentry, "is_tumor", False):
            followers = {t.agent_id for t in sentry.spawned_tumors}
            i = order.index(sentry.agent_id)
            assert set(order[i + 1:i + 1 + len(followers)]) == followers


def test_same_slot_arrivals_are_randomized(monkeypatch):
    def line(*args):
        return [Agent(name, "consumer", consumer_type="hardcore",
                      arrival_time=2, effective_arrival=2) for name in ("a", "b")]
    monkeypatch.setattr("src.simulation._sample_line", line)
    cfg = load_config()
    orders = {tuple(run_one(cfg, seed)["service_order"]) for seed in range(12)}
    assert orders == {("a", "b"), ("b", "a")}


def test_wave_parasites_are_corporeal_at_ticket_arrival():
    cfg = load_config()
    cfg["ticket_mode"] = "waves"
    sim = run_one(cfg, 0)
    parasites = [a for a in sim["scalpers"] if getattr(a, "is_tumor", False)]
    assert parasites
    for agent in parasites:
        assert agent.physical_arrival == agent.ticket_arrival == agent.arrival_time
        assert 3 < agent.physical_arrival <= 7
    for row in sim["queue_buildup"]:
        assert row["Parasite_Corporeal"] == sum(a.ticket_arrival <= row["hour"] for a in parasites)
        assert row["Parasite_Shadow"] == sum(
            a.sentry_arrival <= row["hour"] < a.ticket_arrival for a in parasites)
    at_seven = next(row for row in sim["queue_buildup"] if row["hour"] == 7)
    assert at_seven["Parasite_Shadow"] == 0
    assert at_seven["Parasite_Corporeal"] == len(parasites)
