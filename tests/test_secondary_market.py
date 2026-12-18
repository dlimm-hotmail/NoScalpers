import numpy as np
import pytest
from src.types import Agent
from src.secondary_market import run_secondary_market


class ArrivalRng:
    """Fixed arrival order and repricing draws make adversarial cases explicit."""
    def __init__(self, draw=0):
        self.draw = draw
        self.shuffles = 0

    def shuffle(self, values):
        self.shuffles += 1

    def random(self):
        return self.draw


def seller(name, ask, cost=50, qty=1):
    return Agent(name, "scalper", markup=ask / 100 - 1,
                 items_purchased={"ETB": qty}, unit_costs_by_sku={"ETB": [cost] * qty})


def buyer(name, wtp, budget=1000, demand=1):
    return Agent(name, "consumer", budget=budget, desired={"ETB": demand},
                 desperation_price={"ETB": wtp})


def test_lowest_ask_arrival_order_not_sorted_wtp():
    # Rich buyer arrives first and takes the cheap item. Assortative matching
    # would instead sell both; an unaffordable first listing is never skipped.
    sellers = [seller("expensive", 150), seller("cheap", 100)]
    buyers = [buyer("rich", 200), buyer("limited", 100)]
    rng = ArrivalRng(draw=1)
    result = run_secondary_market(sellers, buyers, {"sku_prices": {"ETB": 100}}, rng)
    assert result["secondary_transactions"] == 1
    assert result["trades"][0]["buyer"] == "rich"
    assert result["trades"][0]["seller"] == "cheap"
    assert rng.shuffles == 2


@pytest.mark.parametrize("cost,expected", [(40, 99), (79.6, 99.5)])
def test_wave2_undercuts_public_ask_with_break_even_floor(cost, expected):
    sellers = [seller("public", 100), seller("repricer", 120, cost)]
    customer = buyer("waiting", 99.5)
    result = run_secondary_market(sellers, [customer],
        {"sku_prices": {"ETB": 100}, "fee_rate": 0.20}, ArrivalRng())
    assert result["secondary_wave1_transactions"] == 0
    assert result["secondary_wave2_transactions"] == 1
    trade = result["trades"][0]
    assert trade["ask"] == pytest.approx(expected)
    assert trade["ask"] >= cost / 0.8
    assert trade["profit"] == pytest.approx(expected * 0.8 - cost)
    assert sellers[1].secondary_profit == pytest.approx(trade["profit"])
    assert customer.remaining_budget == pytest.approx(1000 - expected)
    assert customer.remaining_demand["ETB"] == 0


def test_shared_budget_demand_and_repeated_metrics_do_not_double_clear():
    sellers = [seller("s", 100, qty=3)]
    customer = buyer("b", 200, budget=150, demand=3)
    cfg = {"sku_prices": {"ETB": 100}}
    result = run_secondary_market(sellers, [customer], cfg, np.random.default_rng(4))
    assert result["secondary_transactions"] == 1
    assert customer.remaining_budget == 50
    assert customer.remaining_demand["ETB"] == 2
    assert run_secondary_market(sellers, [customer], cfg) == result
    assert customer.secondary_items_purchased == {"ETB": 1}


def test_repricing_uses_frozen_public_price_not_cascading_undercuts():
    sellers = [seller("public", 100), seller("a", 120), seller("b", 140)]
    result = run_secondary_market(sellers, [buyer("x", 99), buyer("y", 99)],
                                 {"sku_prices": {"ETB": 100}}, ArrivalRng())
    assert [t["ask"] for t in result["trades"]] == [99, 99]


def test_budget_is_shared_across_sku_books_and_excludes_retail_spend():
    vendor = seller("s", 100)
    vendor.items_purchased["Tin"] = 1
    vendor.unit_costs_by_sku["Tin"] = [50]
    customer = buyer("b", 200, budget=250, demand=2)
    customer.desired["Tin"] = 1
    customer.desperation_price["Tin"] = 200
    customer.items_purchased["ETB"] = 1
    customer.unit_costs_by_sku["ETB"] = [100]
    result = run_secondary_market([vendor], [customer],
        {"sku_prices": {"ETB": 100, "Tin": 100}}, ArrivalRng())
    assert result["secondary_transactions"] == 1
    assert customer.remaining_budget == 50
    assert customer.secondary_items_purchased == {"ETB": 1}


def test_multiple_demand_gets_one_purchase_per_wave():
    customer = buyer("b", 200, demand=3)
    result = run_secondary_market([seller("s", 100, qty=3)], [customer],
                                 {"sku_prices": {"ETB": 100}}, ArrivalRng())
    assert [t["wave"] for t in result["trades"]] == [1, 2]
    assert customer.remaining_demand["ETB"] == 1


def test_doubled_resale_pool_draws_fresh_wtp_for_original_and_additional_buyers():
    class IndependentWtpRng(ArrivalRng):
        def __init__(self):
            super().__init__(draw=1)
            self.wtp_draws = iter((1.1, 2.4))
            self.uniform_calls = []

        def uniform(self, low, high):
            self.uniform_calls.append((low, high))
            return next(self.wtp_draws)

    rng = IndependentWtpRng()
    original = buyer("original", 300, budget=200)
    fulfilled = buyer("fulfilled", 300)
    fulfilled.items_purchased["ETB"] = 1
    consumers = [original, fulfilled]
    cfg = {"sku_prices": {"ETB": 100}, "double_secondary_buyers": True}
    result = run_secondary_market([seller("s", 150, qty=2)], consumers, cfg, rng)

    assert result["secondary_original_buyers"] == 1
    assert result["secondary_additional_buyers"] == 1
    assert result["secondary_candidate_buyers"] == 2
    assert rng.uniform_calls == [(1.0, 2.5), (1.0, 2.5)]
    assert result["secondary_transactions"] == 1
    assert result["trades"][0]["buyer"] == "secondary-buyer-0"
    assert original.desperation_price == {"ETB": 300}
    assert original.remaining_demand == {"ETB": 1}
    assert original.items_purchased == {}
    assert original.secondary_items_purchased == {}
    assert len(consumers) == 2
    assert run_secondary_market([seller("s2", 150)], consumers, cfg, rng) is result


def test_doubled_resale_pool_can_clear_two_listings_with_independent_budgets():
    cfg = {"sku_prices": {"ETB": 100}, "double_secondary_buyers": True}
    customer = buyer("original", 0, budget=100)
    result = run_secondary_market([seller("s", 100, qty=2)], [customer], cfg,
                                  np.random.default_rng(0))
    assert result["secondary_transactions"] == 2
    assert len({trade["buyer"] for trade in result["trades"]}) == 2
    assert customer.remaining_budget == 0
    assert result["secondary_profit"] == pytest.approx(74)
