import numpy as np
import pytest

from src.config import load_config, MODEL_FLAGS
from src.simulation import run_one
from src.types import Agent
from src.mechanisms import next_unit_price_and_limit
from src.metrics import compute_metrics
from generate_presentation_tables import apply_ram_profile, MENU_OPTIONS, t_critical_95


def test_wall_clock_and_legacy_labor_are_both_preserved():
    cfg = load_config()
    cfg["use_wall_clock_labor"] = True
    sim = run_one(cfg, 0)
    for agent in sim["scalpers"]:
        assert agent.departure_time >= agent.physical_arrival
        assert agent.labor_minutes() == pytest.approx((agent.departure_time - agent.physical_arrival) * 60)
    metrics = compute_metrics(sim["consumers"], sim["scalpers"], sim["skus"], cfg)
    assert metrics["scalper_hours"] > metrics["legacy_scalper_hours"]


def test_presence_ticketing_keeps_late_followers():
    cfg = load_config()
    cfg["physical_follower_admission"] = True
    for index in (0, 4):
        name, combo, _ = MENU_OPTIONS[index]
        sim = run_one(apply_ram_profile(cfg, combo, name), 0)
        stats = sim["followers"]
        assert stats["mobilized"] == stats["active"] == stats["ticketed"] + stats["back"]
        if index == 0:
            assert stats["ticketed"] == 0
        else:
            assert stats["ticketed"] == sum(a.is_tumor and a.physical_arrival <= 8 + 50 / 60 for a in sim["scalpers"])


def test_waves_have_physical_occupancy_only():
    cfg = load_config()
    cfg.update(physical_follower_admission=True, ticket_mode="waves")
    assert all(row["Parasite_Shadow"] == 0 for row in run_one(cfg, 0)["queue_buildup"])


def test_failed_pass_terminates_and_close_caps_clock(monkeypatch):
    cfg = load_config()
    cfg.update(spend_cap_enabled=True, spend_cap_dollars=1, exit_on_failed_pass=True,
               enforce_store_close=True, use_wall_clock_labor=True)
    agent = Agent("one", "scalper", arrival_time=1, desired={"UPC": 1},
                  priority=["UPC"], budget=1000)
    monkeypatch.setattr("src.simulation._sample_line", lambda *args: [agent])
    run_one(cfg, 0)
    assert agent.failed_passes == agent.turns_completed == 1
    assert agent.departure_time == pytest.approx(9 + 1 / 60)


def test_close_prevents_partial_checkout(monkeypatch):
    cfg = load_config()
    cfg.update(enforce_store_close=True, use_wall_clock_labor=True, interaction_time_min=2)
    agent = Agent("one", "scalper", arrival_time=15 + 59/60, desired={"UPC": 1},
                  priority=["UPC"], budget=1000)
    monkeypatch.setattr("src.simulation._sample_line", lambda *args: [agent])
    sim = run_one(cfg, 0)
    assert sim["final_clock"] == 420
    assert not agent.items_purchased
    assert agent.departure_time == 16


def test_fee_based_second_tier_and_t_critical():
    cfg = {"app_coupon_enabled": True, "fee_based_tier2": True, "fee_rate": .13}
    agent = Agent("one", "scalper", markup=1.2, items_purchased={"UPC": 1})
    assert next_unit_price_and_limit(agent, "UPC", 180, cfg)[1] == 0
    cfg["fee_based_tier2"] = False
    assert next_unit_price_and_limit(agent, "UPC", 180, cfg)[1] == 2
    assert t_critical_95(29) == pytest.approx(2.045229642, rel=1e-8)
