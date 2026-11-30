from typing import List
from math import ceil
import numpy as np
from src.ram import sample_store_rams
from src.types import Agent
from src.config import build_skus, population_scaled_value, validate
from src.distributions import (join_probability, sample_consumer_type,
                               get_consumer_budget, get_priority,
                               sample_desired_budgeted, sample_desperation,
                               sample_party, sample_patience, sample_markup)
from src.waitlist import Waitlist
from src.mechanisms import (turn_cap, turn_max_for_sku, min_cooloff_wait,
                            total_qty_limit, next_unit_price_and_limit)
from src.ram import sample_store_rams
from src.scalper_behavior import pick_behavior, build_desired


def _make_agent(aid, atype, rng, cfg, arrival_hour, supply_snapshot):
    party, has_child, age = sample_party(rng)
    if atype == "scalper":
        party, has_child, age = 1, False, None
    if atype == "scalper":
        behavior_id = pick_behavior(rng, cfg)
        consumer_type = ""
        priority = get_priority("scalper", "", cfg)
        desired = build_desired(rng, cfg, supply_snapshot, behavior_id)
        budget = float(rng.uniform(cfg["scalper_credit_min"], cfg["scalper_credit_max"]))
    else:
        consumer_type = sample_consumer_type(rng, cfg)
        priority = get_priority("consumer", consumer_type, cfg)
        budget = get_consumer_budget(rng, consumer_type, cfg)
        desired = sample_desired_budgeted(rng, cfg, budget, priority, consumer_type)
    a = Agent(agent_id=aid, agent_type=atype, party_size=party,
              has_child=has_child, child_age=age)
    a.consumer_type = consumer_type
    a.priority = priority
    a.desired = desired
    a.budget = budget
    a.desperation_price = sample_desperation(rng, desired, cfg)
    a.arrival_time = arrival_hour
    a.effective_arrival = a.arrival_time
    a.patience_ceiling_min = sample_patience(rng, a)
    if atype == "scalper":
        a.markup = sample_markup(rng, cfg)
    return a


def _sample_line(cfg, rng, supply_snapshot):
    prices = [(msrp, cfg["sku_checkout_prices"][sku])
              for sku, msrp in cfg["sku_prices"].items()]
    start = float(cfg["lineup_start_hour"])
    duration_min = (cfg["store_close_hour"] - start) * 60
    interval = cfg["lineup_interval_minutes"]
    entrants = []
    for slot in range(ceil(duration_min / interval)):
        arrival_hour = start + slot * interval / 60
        joined = []
        for atype, key in (("consumer", "collector_lineup"), ("scalper", "scalper_lineup")):
            probability = sum(join_probability(rng, msrp, checkout, cfg[key])
                              for msrp, checkout in prices) / len(prices)
            if rng.random() < probability:
                joined.append(atype)
        if len(joined) == 2 and rng.random() < 0.5:
            joined.reverse()
        for atype in joined:
            entrants.append(_make_agent(f"{atype}-{slot}", atype, rng, cfg,
                                        arrival_hour, supply_snapshot))
    return entrants


def _apply_network(pending, eligible, agent_type, probability, follower_limits, rng):
    candidates = [agent for agent in eligible
                  if agent.agent_type == agent_type and rng.random() < probability]
    minimum, maximum = follower_limits
    if len(candidates) < minimum + 1:
        return pending

    anchor, *followers = candidates[:maximum + 1]
    anchor.networked = True
    for agent in followers:
        agent.networked = True
        agent.effective_arrival = anchor.effective_arrival
        agent.enter_time = anchor.enter_time

    follower_ids = {agent.agent_id for agent in followers}
    reordered = []
    for agent in pending:
        if agent.agent_id not in follower_ids:
            reordered.append(agent)
        if agent is anchor:
            reordered.extend(followers)
    return reordered


def run_one(cfg: dict, seed: int):
    validate(cfg)
    rng = np.random.default_rng(seed)
    skus = build_skus(cfg, rng)
    skus_by_id = {s.sku_id: s for s in skus}
    open_h = float(cfg["store_open_hour"])
    interaction = float(cfg.get("interaction_time_min", 1))

    supply_snapshot = {s.sku_id: s.supply for s in skus}
    agents = _sample_line(cfg, rng, supply_snapshot)
    consumers = [a for a in agents if a.agent_type == "consumer"]
    scalpers = [a for a in agents if a.agent_type == "scalper"]

    # Store opens: reveal today's randomized RAM profile
    cfg, active_rams = sample_store_rams(cfg, rng)

    mode = cfg.get("ticket_distribution_mode", "arrival")
    event_time = None
    if mode == "random_time":
        event_time = float(rng.uniform(cfg["ticket_window_start"],
                                       cfg["ticket_window_end"]))

    def present(a):
        if mode == "arrival":
            return False
        if mode == "random_time":
            return a.arrival_time <= event_time
        if mode == "waves":
            return a.arrival_time <= cfg["ticket_window_end"]
        return False

    for a in agents:
        a.enter_time = -1.0 if present(a) else max(0.0, (a.arrival_time - open_h) * 60)

    pending = sorted(agents, key=lambda a: (a.enter_time, a.effective_arrival, a.arrival_time))
    if mode == "random_time" and cfg.get("ticket_assignment") == "random":
        front = [a for a in pending if a.enter_time < 0]
        back  = [a for a in pending if a.enter_time >= 0]
        rng.shuffle(front)
        pending = front + back

    if cfg.get("collusion_enabled", False):
        population = cfg["city_population"]
        collector_prob = population_scaled_value(population, cfg["collector_network_prob"])
        scalper_prob = population_scaled_value(population, cfg["scalper_network_prob"])
        pending = _apply_network(pending, pending, "consumer", collector_prob, (1, 3), rng)
        first_third = pending[:len(pending) // 3]
        pending = _apply_network(pending, first_third, "scalper", scalper_prob, (3, 6), rng)

    waitlist = Waitlist()
    current_time = 0.0
    pi = 0
    step = 0
    while pi < len(pending) or not waitlist.is_empty():
        step += 1
        while pi < len(pending) and pending[pi].enter_time <= current_time:
            waitlist.add(pending[pi], current_time)
            pi += 1

        if cfg.get("debug_service_order", False):
            q_info = [(a.agent_id, getattr(a, "earliest_serve_time", "MISSING")) for a in waitlist._q]
            print(f"--- STEP {step} | clock={current_time} | pi={pi}/{len(pending)} | queue={q_info}")

        agent = waitlist.first_ready(current_time)

        if agent is None:
            candidates = []
            if pi < len(pending):
                candidates.append(pending[pi].enter_time)
            nxt = waitlist.min_eligible(current_time)
            if nxt is not None:
                candidates.append(nxt)
            if cfg.get("debug_service_order", False):
                print(f"    [agent is None] nxt={nxt} candidates={candidates}")
            if not candidates:
                if cfg.get("debug_service_order", False):
                    print("    [BREAKING OUT OF LOOP]")
                break
            current_time = max(current_time, min(candidates))
            continue
        # ---- only now is agent guaranteed non-None ----
        prev = dict(agent.items_purchased)

        # DEBUG: log service order
        if cfg.get("debug_service_order", False):
            print(f"  t={current_time:.0f} pos={waitlist._q.index(agent)+1} "
                  f"type={agent.agent_type:8s} id={agent.agent_id}")

        # External wait this turn = time since their timer opened
        ext = current_time - agent.last_ready_time
        if ext > 0:
            agent.cumulative_external_wait_min += ext

        # Patience check at start of turn (cooldown already counted in total)
        if agent.total_time_in_store_min() > agent.patience_ceiling_min:
            waitlist.remove(agent)
            agent.exited = True
            continue

        # 3. Process the turn
        cap = turn_cap(agent, cfg)
        tot_lim = total_qty_limit(agent, cfg)
        priority = agent.priority

        # live cash = personal budget minus what they've already spent
        sku_prices = {s.sku_id: s.retail_price for s in skus}
        personal_left = agent.budget - agent.total_spend(sku_prices)
        remaining_cap = min(cap, personal_left)
        total_this_turn = 0

        for sku_id in priority:
            want = agent.desired.get(sku_id, 0) - agent.items_purchased.get(sku_id, 0)
            if want <= 0:
                continue
            sku = skus_by_id[sku_id]
            if sku.remaining <= 0:
                continue
            unit_price, tier_cap = next_unit_price_and_limit(
                agent, sku_id, sku.retail_price, cfg
            )
            if tier_cap <= 0 or remaining_cap < unit_price:
                continue
            afford = int(remaining_cap // unit_price)
            sku_max = turn_max_for_sku(agent, sku_id, cfg)   # per-SKU, dict-aware
            can = min(want, afford, sku.remaining, sku_max,
                      tier_cap, tot_lim - total_this_turn)
            if can <= 0:
                continue
            agent.items_purchased[sku_id] = agent.items_purchased.get(sku_id, 0) + can
            agent.unit_costs_by_sku.setdefault(sku_id, []).extend([unit_price] * can)
            sku.remaining -= can
            remaining_cap -= can * unit_price
            total_this_turn += can

        if cfg.get("debug_purchase_log", False):
            pos = waitlist._q.index(agent) + 1 if agent in waitlist._q else -1
            bought = {s: agent.items_purchased.get(s, 0) - prev.get(s, 0) for s in skus_by_id}
            rem = {s.sku_id: s.remaining for s in skus}
            log = " ".join(f"{skus_by_id[s].sku_id}={bought[s]}" for s in priority)
            logr = " ".join(f"{s}={rem[s]}" for s in skus_by_id)
            print(f"[{current_time:7.0f}] pos={pos:>3} {agent.agent_type:<8} "
                  f"{agent.agent_id:<5} buy: {log}  rem: {logr}")

        agent.cumulative_interaction_min += interaction
        agent.turns_completed += 1
        current_time += interaction

        # 4. Re-enter (stay in place, set gate timer) or exit
        spent = agent.total_spend({s.sku_id: s.retail_price for s in skus})
        budget_left = agent.budget - spent

        can_progress = False
        for sku_id in priority:
            if agent.desired.get(sku_id, 0) - agent.items_purchased.get(sku_id, 0) > 0:
                sku = skus_by_id[sku_id]
                if sku.remaining > 0:
                    next_price, tier_cap = next_unit_price_and_limit(
                        agent, sku_id, sku.retail_price, cfg
                    )
                    if tier_cap > 0 and budget_left >= next_price:
                        can_progress = True
                        break

        if agent.still_wants() and can_progress and \
           agent.total_time_in_store_min() <= agent.patience_ceiling_min:
            # Step aside: remove from current position, re-append at the back.
            # The queue wait behind the other customers IS the primary friction;
            # the cooldown is an ADDITIONAL wait on top of it.
            waitlist.remove(agent)
            waitlist.add(agent, current_time)
            cooloff = min_cooloff_wait(agent, cfg)
            agent.earliest_serve_time = current_time + cooloff
            agent.last_ready_time = current_time + cooloff
            agent.cumulative_internal_wait_min += cooloff
        else:
            if cfg.get("debug_service_order", False):
                print(f"    [REMOVING {agent.agent_id}] before={[a.agent_id for a in waitlist._q]}")
            waitlist.remove(agent)
            if cfg.get("debug_service_order", False):
                print(f"    [AFTER REMOVE] after={[a.agent_id for a in waitlist._q]}")
            agent.exited = True

    return {"consumers": consumers, "scalpers": scalpers, "skus": skus,
            "final_clock": current_time, "active_rams": active_rams}
