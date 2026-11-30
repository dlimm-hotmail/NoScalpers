from typing import Dict, List, Tuple
from src.types import Agent


def run_secondary_market(scalpers: List[Agent], consumers: List[Agent],
                         cfg: dict) -> Dict[str, float]:
    """Match scalper asking prices to consumer desperation prices.
    Returns resale revenue, realized marginal profit, and transaction counts."""
    sku_prices = cfg["sku_prices"]
    # Build scalper offers: sku -> list of (ask_price, actual_unit_cost_paid)
    offers: Dict[str, List[Tuple[float, float]]] = {}
    for s in scalpers:
        for sku, qty in s.items_purchased.items():
            if qty > 0:
                ask = sku_prices[sku] * (1.0 + s.markup)
                costs = s.unit_costs_by_sku.get(sku, [sku_prices[sku]] * qty)
                offers.setdefault(sku, []).extend((ask, c) for c in costs)

    # Build consumer unsatisfied wants: (sku, desperation_price)
    wants: Dict[str, List[float]] = {}
    for c in consumers:
        for sku, want in c.desired.items():
            short = want - c.items_purchased.get(sku, 0)
            if short > 0:
                dprice = c.desperation_price.get(sku, sku_prices[sku])
                wants.setdefault(sku, []).extend([dprice] * short)

    # Greedy match: lowest ask to highest willingness.
    revenue = 0.0
    profit = 0.0
    transaction_cost = float(cfg.get("scalper_transaction_cost", 8))
    txns = 0
    for sku in set(offers) & set(wants):
        asks = sorted(offers[sku], key=lambda x: x[0])
        bids = sorted(wants[sku], reverse=True)
        i = 0
        for bid in bids:
            if i < len(asks) and bid >= asks[i][0]:
                ask_price, unit_cost = asks[i]
                revenue += ask_price
                profit += ask_price - unit_cost - transaction_cost
                txns += 1
                i += 1
    return {"secondary_revenue": revenue,
            "secondary_profit": profit,
            "secondary_transactions": txns,
            "secondary_skus_matched": len(set(offers) & set(wants))}