"""Two-wave per-SKU lowest-ask order books, cleared once at 16:00."""
from dataclasses import dataclass
import numpy as np
from src.types import Agent
from src.distributions import sample_desperation

@dataclass
class Listing:
    seller: Agent
    ask_price: float
    acquisition_cost: float

def run_secondary_market(scalpers, consumers, cfg, rng=None):
    """One unit per buyer per SKU per wave. Repeated metric reads are idempotent.

    Retail purchases stay separate for attribution. run_one supplies its live RNG;
    standalone callers retain the three-argument API and default to seed zero.
    """
    agents = scalpers + consumers
    cached = next((a._secondary_result for a in agents
                   if hasattr(a, "_secondary_result")), None)
    if cached is not None:
        return cached
    if rng is None:
        rng = np.random.default_rng(int(cfg.get("seed", 0)))
    fee = float(cfg.get("fee_rate", 0.13))
    probability = float(cfg.get("reprice_prob", 0.80))
    step = float(cfg.get("undercut_step", 1.00))
    if not 0 <= fee < 1 or not 0 <= probability <= 1 or step < 0:
        raise ValueError("Invalid secondary fee, repricing probability, or undercut step")
    books = {}
    for seller in scalpers:
        for sku, qty in seller.items_purchased.items():
            costs = seller.unit_costs_by_sku.get(sku, [cfg["sku_prices"][sku]] * qty)
            for cost in costs[:qty]:
                books.setdefault(sku, []).append(Listing(
                    seller, cfg["sku_prices"][sku] * (1 + seller.markup), cost))
    for buyer in consumers:
        buyer.remaining_budget = max(0.0, buyer.budget - buyer.total_spend(cfg["sku_prices"]))
        buyer.remaining_demand = {sku: max(0, qty - buyer.items_purchased.get(sku, 0))
                                  for sku, qty in buyer.desired.items()}
    interested_buyers = [
        buyer for buyer in consumers
        if any(buyer.remaining_demand.get(sku, 0) > 0 for sku in books)
    ]
    market_buyers = list(interested_buyers)
    if cfg.get("double_secondary_buyers", False):
        # One additional resale-only customer per original interested customer.
        # Mirror unmet demand and available cash, then draw each customer's WTP independently.
        for index, buyer in enumerate(interested_buyers):
            market_buyers.append(Agent(
                agent_id=f"secondary-buyer-{index}",
                agent_type="consumer",
                consumer_type=buyer.consumer_type,
                remaining_budget=buyer.remaining_budget,
                remaining_demand=dict(buyer.remaining_demand),
            ))
        willingness = {
            buyer.agent_id: sample_desperation(
                rng, {sku: qty for sku, qty in buyer.remaining_demand.items() if sku in books}, cfg
            )
            for buyer in market_buyers
        }
    else:
        willingness = {buyer.agent_id: buyer.desperation_price for buyer in market_buyers}

    result = {"secondary_revenue": 0.0, "secondary_profit": 0.0,
              "secondary_original_buyers": len(interested_buyers),
              "secondary_additional_buyers": len(market_buyers) - len(interested_buyers),
              "secondary_candidate_buyers": len(market_buyers),
              "secondary_transactions": 0, "secondary_skus_matched": 0,
              "secondary_wave1_transactions": 0, "secondary_wave2_transactions": 0,
              "secondary_repriced": 0, "clearing_hour": 16.0, "trades": []}
    # Stable SKU order avoids dependence on Python's randomized hash seed.
    for sku in sorted(books):
        listings = books[sku]
        buyers = [b for b in market_buyers if b.remaining_demand.get(sku, 0) > 0]
        if buyers:
            result["secondary_skus_matched"] += 1
        for wave in (1, 2):
            listings.sort(key=lambda item: item.ask_price)
            arrivals = [b for b in buyers if b.remaining_demand[sku] > 0]
            rng.shuffle(arrivals)
            for buyer in arrivals:
                if not listings:
                    break
                listing = listings[0]
                ask = listing.ask_price
                if (willingness[buyer.agent_id].get(sku, cfg["sku_prices"][sku]) < ask
                        or buyer.remaining_budget < ask):
                    continue
                gain = ask * (1 - fee) - listing.acquisition_cost
                listing.seller.secondary_profit += gain
                buyer.remaining_budget -= ask
                buyer.remaining_demand[sku] -= 1
                buyer.secondary_items_purchased[sku] = buyer.secondary_items_purchased.get(sku, 0) + 1
                result["secondary_revenue"] += ask
                result["secondary_profit"] += gain
                result["secondary_transactions"] += 1
                result[f"secondary_wave{wave}_transactions"] += 1
                result["trades"].append({"wave": wave, "sku": sku, "ask": ask,
                    "cost": listing.acquisition_cost, "seller": listing.seller.agent_id,
                    "buyer": buyer.agent_id, "profit": gain})
                listings.pop(0)
            if wave == 1 and listings:
                public_lowest_ask = min(item.ask_price for item in listings)
                for item in listings:
                    if item.ask_price > public_lowest_ask and rng.random() < probability:
                        item.ask_price = max(item.acquisition_cost / (1 - fee),
                                             public_lowest_ask - step)
                        result["secondary_repriced"] += 1
    for agent in agents:
        agent._secondary_result = result
    return result
