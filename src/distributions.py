from math import exp, log, pi, sqrt
from typing import List, Dict
import numpy as np
from src.types import Agent


# ---- Line entry ----
def join_probability(rng: np.random.Generator, msrp: float, checkout_price: float,
                     params: dict) -> float:
    # Logistic scale chosen to preserve the configured standard deviation.
    willingness = rng.logistic(msrp + params["wtp_mean_offset_dollars"],
                               params["wtp_std_dollars"] * sqrt(3) / pi)
    residual = checkout_price - willingness
    logit = params["logit_intercept"] + params["logit_slope_per_dollar"] * residual
    # Evaluate the sigmoid without overflowing on extreme residuals.
    if logit >= 0:
        return 1 / (1 + exp(-logit))
    odds = exp(logit)
    return odds / (1 + odds)


def sample_consumer_type(rng, cfg):
    wt = cfg.get("consumer_type_weights", {"hardcore":.2,"enthusiast":.5,"budget":.3})
    opts = list(wt.keys()); ps = np.array([wt[o] for o in opts], float); ps/=ps.sum()
    return str(rng.choice(opts, p=ps))


def get_consumer_budget(rng, ctype, cfg):
    base = float(cfg.get("consumer_budgets", {}).get(ctype, 200))
    return float(base * rng.uniform(0.85, 1.15))


def get_priority(agent_type, ctype, cfg):
    if agent_type == "scalper":
        return list(cfg.get("scalper_priority", ["UPC","ETB","Bundle","Tin","Single"]))
    return list(cfg.get("consumer_priorities", {}).get(
        ctype, ["UPC","ETB","Bundle","Tin","Single"]))


SKU_DEMAND = {
    "ETB":    [(0,.30),(1,.30),(2,.20),(3,.10),(4,.05),(5,.05)],
    "Tin":    [(0,.45),(1,.30),(2,.15),(3,.10)],
    "Bundle": [(0,.30),(1,.25),(2,.25),(3,.15),(4,.05)],
    "UPC":    [(0,.40),(1,.30),(2,.20),(3,.10)],
    "Single": {
        "hardcore":   [(0, 0.30), (1, 0.20), (2, 0.20), (3, 0.15), (4, 0.10), (5, 0.05)],
        "enthusiast": [(0, 0.85), (1, 0.10), (2, 0.05)],
        "budget":     [(1, 0.10), (4, 0.20), (5, 0.30), (6, 0.20), (8, 0.10), (10, 0.10)],
    },
}

def _sample_qty(rng, sku, ctype):
    table = SKU_DEMAND.get(sku, {})
    if isinstance(table, dict):
        dist = table.get(ctype, [(0, 1.0)])
    else:
        dist = table  # fallback: flat per-SKU list (no per-type split)
    qs = [q for q, _ in dist]
    ps = np.array([p for _, p in dist], dtype=float)
    ps /= ps.sum()
    return int(rng.choice(qs, p=ps))

def sample_desired_budgeted(rng, cfg, budget, priority, ctype):
    desired = {s: 0 for s in priority}
    rem = budget
    for sku in priority:
        want = _sample_qty(rng, sku, ctype)   # <-- was: _sample_qty(rng, sku)
        if want <= 0:
            continue
        price = cfg["sku_checkout_prices"][sku]
        if want * price <= rem:
            desired[sku] = want
            rem -= want * price
        else:
            afford = int(rem // price)
            desired[sku] = min(want, afford)
            rem -= desired[sku] * price
    return desired


SECONDHAND_PRICE_FLOOR = 0.02
SECONDHAND_PRICE_MIDPOINT = 1.5
SECONDHAND_PRICE_SCALE = (2.0 - SECONDHAND_PRICE_MIDPOINT) / log(99)


def sample_desperation(rng, desired, cfg):
    prices = {}
    for sku, quantity in desired.items():
        if quantity <= 0:
            continue
        if rng.random() < SECONDHAND_PRICE_FLOOR:
            # This buyer accepts any modeled resale ask for the product.
            prices[sku] = float("inf")
        else:
            multiple = rng.logistic(SECONDHAND_PRICE_MIDPOINT, SECONDHAND_PRICE_SCALE)
            prices[sku] = cfg["sku_prices"][sku] * max(0.0, float(multiple))
    return prices


def sample_party(rng):
    r = rng.random()
    if r < .70: return (1, False, None)
    if r < .85: return (2, False, None)
    return (2, True, int(rng.integers(2,12)))


def sample_patience(rng, agent):
    t = agent.arrival_time
    if t <= 3: base = rng.uniform(600,1200)
    elif t <= 6: base = rng.uniform(300,500)
    elif t <= 8: base = rng.uniform(120,240)
    else: base = rng.uniform(60,150)
    if agent.has_child:
        base = min(base, 120 if (agent.child_age or 0)<=6 else 180)
    return float(base)


def sample_markup(rng, cfg):
    lo = float(cfg.get("scalper_markup_min", 0.4))
    hi = float(cfg.get("scalper_markup_max", 1.5))
    return float(rng.uniform(lo, hi))
