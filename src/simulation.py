import numpy as np
from src.types import Agent
from src.config import build_skus, validate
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


def _sample_bounded_power_law(rng, low: int = 2, high: int = 8, alpha: float = 1.8) -> int:
    """Discrete bounded Pareto / power-law draw over [2, 8]."""
    ks = np.arange(low, high + 1, dtype=float)
    weights = ks ** (-alpha)
    weights /= weights.sum()
    return int(rng.choice(ks, p=weights))


def _sample_line(cfg, rng, supply_snapshot):
    """Phased arrival process with pre-4:00 AM scalper tumor mobilization:
    - Scalpers: concentrated 1:00-4:00 AM, tapering at 5:00 AM, 0 standalone after 5:00 AM.
      Each pre-4:00 AM sentry has a 50% chance to spawn k ~ Pareto(2, 8) tumors.
    - Collectors:
      * 1:00-3:00 AM: small early-bird wave (Hardcore-heavy).
      * 3:00-5:00 AM: sparse overnight trickle.
      * 5:00-7:00 AM: morning trickle.
      * 7:00-9:00 AM: independent morning surge (Enthusiast & Budget heavy).
      * 9:00-16:00 PM: post-opening walk-in consumers.
    """
    entrants = []
    # Independent streams keep collector demand unchanged by sentry/cohort draws.
    collector_rng = np.random.default_rng(int(rng.integers(0, 2**63)))
    pop_scale = max(1.0, cfg["city_population"] / 21000.0)
    scale = min(2.5, 1.0 + 0.35 * np.log1p(pop_scale - 1.0))

    # --- 1. Scalper Sentry Arrivals (1:00 AM - 5:00 AM) ---
    scalper_slots = (
        [((6 + s) / 6.0, 0.36 * scale) for s in range(18)] +
        [((24 + s) / 6.0, 0.15 * scale) for s in range(6)]
    )
    mobilize_prob = float(cfg.get("scalper_mobilize_prob", 0.50))

    s_idx = 0
    for arrival_hour, prob in scalper_slots:
        if rng.random() < min(0.95, prob):
            sentry = _make_agent(f"scalper-{s_idx}", "scalper", rng, cfg,
                                 arrival_hour, supply_snapshot)
            sentry.is_tumor = False
            sentry.sentry_arrival = arrival_hour
            sentry.spawned_tumors = []
            s_idx += 1
            entrants.append(sentry)

            # Pre-4:00 AM sentries have 50% chance to mobilize Pareto(2, 8) tumors
            if arrival_hour < 4.0 and rng.random() < mobilize_prob:
                n_tumors = _sample_bounded_power_law(rng, 2, 8, alpha=1.8)
                sentry.networked = True
                for _ in range(n_tumors):
                    # Placeholder arrival_time; resolved by ticketing mode in run_one()
                    tumor = _make_agent(f"scalper-{s_idx}", "scalper", rng, cfg,
                                        arrival_hour, supply_snapshot)
                    s_idx += 1
                    tumor.networked = True
                    tumor.is_tumor = True
                    tumor.sentry_id = sentry.agent_id
                    tumor.sentry_arrival = sentry.arrival_time
                    sentry.spawned_tumors.append(tumor)
                    entrants.append(tumor)

    # --- 2. Phased Collector Arrivals ---
    rng = collector_rng
    c_idx = 0

    def _spawn_consumer(arr_h: float, ctype: str):
        nonlocal c_idx
        a = _make_agent(f"consumer-{c_idx}", "consumer", rng, cfg, arr_h, supply_snapshot)
        c_idx += 1
        a.is_tumor = False
        a.consumer_type = ctype
        a.priority = get_priority("consumer", ctype, cfg)
        a.budget = get_consumer_budget(rng, ctype, cfg)
        a.desired = sample_desired_budgeted(rng, cfg, a.budget, a.priority, ctype)
        a.desperation_price = sample_desperation(rng, a.desired, cfg)
        return a

    # Independent Poisson processes for each collector segment in each 10-min
    # slot. Morning intensity is exogenous, never a function of scalper headcount.
    phases = cfg.get("collector_arrival_phases", [
        {"start": 1, "end": 3, "rate": 0.30, "weights": [0.70, 0.25, 0.05]},
        {"start": 3, "end": 5, "rate": 0.12, "weights": [0.55, 0.35, 0.10]},
        {"start": 5, "end": 7, "rate": 0.45, "weights": [0.30, 0.55, 0.15]},
        {"start": 7, "end": 9, "rate": 2.50, "weights": [0.12, 0.50, 0.38]},
    ])
    for phase in phases:
        for slot in range(round(phase["start"] * 6), round(phase["end"] * 6)):
            for ctype, weight in zip(("hardcore", "enthusiast", "budget"), phase["weights"]):
                count = rng.poisson(float(phase["rate"]) * scale * weight)
                for _ in range(count):
                    entrants.append(_spawn_consumer(slot / 6.0, ctype))

    # Phase E (9:00-16:00 PM): Post-opening walk-in consumers
    prices = [(msrp, cfg["sku_checkout_prices"][sku])
              for sku, msrp in cfg["sku_prices"].items()]
    for s in range(42):
        arr_h = (54 + s) / 6.0
        prob = sum(join_probability(rng, msrp, checkout, cfg["collector_lineup"])
                   for msrp, checkout in prices) / len(prices)
        if rng.random() < prob * 0.35:
            a = _make_agent(f"consumer-{c_idx}", "consumer", rng, cfg,
                            arr_h, supply_snapshot)
            a.is_tumor = False
            entrants.append(a)
            c_idx += 1

    return entrants


def run_one(cfg: dict, seed: int):
    validate(cfg)
    rng = np.random.default_rng(seed)
    skus = build_skus(cfg, rng)
    skus_by_id = {s.sku_id: s for s in skus}
    open_h = float(cfg["store_open_hour"])
    interaction = float(cfg.get("interaction_time_min", 1))
    enforce_close = bool(cfg.get("enforce_store_close", False))
    closing_time = (float(cfg["store_close_hour"]) - open_h) * 60.0

    supply_snapshot = {s.sku_id: s.supply for s in skus}
    agents = _sample_line(cfg, rng, supply_snapshot)
    consumers = [a for a in agents if a.agent_type == "consumer"]
    scalpers = [a for a in agents if a.agent_type == "scalper"]

    # Store opens: reveal today's randomized RAM profile
    cfg, active_rams = sample_store_rams(cfg, rng)

    # --- 4-State Ticketing & Tumor Mobilization Resolution ---
    # States: "none" | "sequential" | "random" | "waves"
    t_mode = cfg.get("ticket_mode", "none")
    ticket_hour = float(cfg.get("ticket_window_end", 7.0))  # 7:00 AM ticket handoff
    collusion = bool(cfg.get("collusion_enabled", True))

    active_agents = []
    for a in agents:
        is_tumor = getattr(a, "is_tumor", False)
        if not is_tumor:
            a.effective_arrival = a.arrival_time
            active_agents.append(a)
            continue

        # If collusion is disabled, tumors never mobilize
        if not collusion:
            continue

        if t_mode == "none":
            # No ticketing: all tumors show up and inherit sentry's arrival (n+1 cut)
            a.arrival_time = a.sentry_arrival
            a.effective_arrival = a.sentry_arrival
            active_agents.append(a)

        elif cfg.get("physical_follower_admission", False) and t_mode in ("sequential", "random"):
            # Draw physical arrivals for every mobilized follower; retain late entrants.
            a.arrival_time = a.sentry_arrival
            a.effective_arrival = a.sentry_arrival
            active_agents.append(a)

        elif t_mode == "sequential":
            # 50% arrive before 7:00 AM ticketing (get n+1 ticket with sentry);
            # 50% miss ticketing and leave for another store.
            if rng.random() < 0.50:
                a.arrival_time = float(rng.uniform(a.sentry_arrival, ticket_hour))
                a.effective_arrival = a.sentry_arrival
                active_agents.append(a)

        elif t_mode == "random":
            # 50% arrive before 7:00 AM ticketing (get a random lottery ticket);
            # 50% miss ticketing and leave for another store.
            if rng.random() < 0.50:
                a.arrival_time = float(rng.uniform(a.sentry_arrival, ticket_hour))
                a.effective_arrival = a.arrival_time
                active_agents.append(a)

        elif t_mode == "waves":
            # Sentry at 3:00 AM calls tumors to make 5:00 AM wave:
            # - 75% make 5:00 AM wave (5+7+9 AM color chain)
            # - 10% make 7:00 AM wave (7+9 AM color chain)
            # - 15% miss and leave for another store.
            # (If sentry arrived 3:00-4:00 AM, sentry is in 5:00 AM wave and calls
            #  tumors for 7:00 AM wave: 75% make 7:00 AM, 25% miss and go elsewhere.)
            roll = rng.random()
            if a.sentry_arrival <= 3.0:
                if roll < 0.75:
                    a.arrival_time = float(rng.uniform(3.05, 5.0))
                    a.effective_arrival = a.arrival_time
                    active_agents.append(a)
                elif roll < 0.85:
                    a.arrival_time = float(rng.uniform(5.05, 7.0))
                    a.effective_arrival = a.arrival_time
                    active_agents.append(a)
            else:
                if roll < 0.75:
                    a.arrival_time = float(rng.uniform(5.05, 7.0))
                    a.effective_arrival = a.arrival_time
                    active_agents.append(a)

    # Ticket eligibility above is retained separately from physical arrival.
    # Wave participants must be physically present for their ticket chain.
    # Other modes retain late materialization of reserved n+1 positions.
    for a in active_agents:
        a.ticket_arrival = a.arrival_time
        if getattr(a, "is_tumor", False):
            # Retain the late-arrival draw in every mode so this telemetry fix
            # does not shift subsequent queue-order or secondary-market RNG draws.
            late_arrival = float(rng.integers(51, 55)) / 6.0
            a.physical_arrival = a.ticket_arrival if t_mode == "waves" else late_arrival
            a.arrival_time = a.physical_arrival
            if cfg.get("physical_follower_admission", False) and t_mode in ("sequential", "random"):
                a.ticket_arrival = a.physical_arrival
                if t_mode == "random" or a.physical_arrival > ticket_hour:
                    a.effective_arrival = a.physical_arrival
        else:
            a.physical_arrival = a.arrival_time
    from src.queue_telemetry import queue_buildup
    physical_only = cfg.get("physical_follower_admission", False) and t_mode == "waves"
    queue_series = queue_buildup(active_agents, physical_only=physical_only)
    # Shuffle before stable time sorting, so same-slot unrelated arrivals have
    # uniform order. Reserved cohorts remain directly behind their sentry.
    rng.shuffle(active_agents)
    tie_order = {a.agent_id: i for i, a in enumerate(active_agents)}
    def line_key(a):
        owner = getattr(a, "sentry_id", a.agent_id)
        return (a.enter_time, a.effective_arrival, tie_order[owner],
                int(getattr(a, "is_tumor", False)), tie_order[a.agent_id])

    # Keep only active scalpers in the scalpers list so unmobilized tumors aren't counted
    scalpers = [a for a in active_agents if a.agent_type == "scalper"]

    if t_mode == "none":
        for a in active_agents:
            a.enter_time = max(0.0, (a.effective_arrival - open_h) * 60.0)
        pending = sorted(active_agents, key=line_key)

    elif t_mode == "sequential":
        for a in active_agents:
            a.enter_time = -1.0 if a.ticket_arrival <= ticket_hour else max(0.0, (a.ticket_arrival - open_h) * 60.0)
        pending = sorted(active_agents, key=line_key)

    elif t_mode == "random":
        front = []
        back = []
        for a in active_agents:
            if a.ticket_arrival <= ticket_hour:
                a.enter_time = -1.0
                front.append(a)
            else:
                a.enter_time = max(0.0, (a.ticket_arrival - open_h) * 60.0)
                back.append(a)
        rng.shuffle(front)
        back.sort(key=lambda a: a.enter_time)
        pending = front + back

    elif t_mode == "waves":
        # Color-coded checkpoint waves: 3:00 AM, 5:00 AM, 7:00 AM, 9:00 AM.
        # Everyone is an honest line participant in the wave matching their full color chain.
        wave_times = [float(t) for t in cfg.get("wave_times_hours", [3.0, 5.0, 7.0, 9.0])]
        wave_buckets = {w: [] for w in wave_times}
        wave_buckets["after_open"] = []

        for a in active_agents:
            eligible_waves = [w for w in wave_times if a.ticket_arrival <= w]
            if eligible_waves:
                first_wave = eligible_waves[0]
                a.enter_time = -1.0
                wave_buckets[first_wave].append(a)
            else:
                a.enter_time = max(0.0, (a.ticket_arrival - open_h) * 60.0)
                wave_buckets["after_open"].append(a)

        ordered = []
        for w in wave_times:
            bucket = wave_buckets[w]
            bucket.sort(key=lambda a: a.ticket_arrival)
            ordered.extend(bucket)

        wave_buckets["after_open"].sort(key=lambda a: a.enter_time)
        pending = ordered + wave_buckets["after_open"]

    for a in active_agents:
        a.use_wall_clock_labor = bool(cfg.get("use_wall_clock_labor", False))

    followers = [a for a in scalpers if getattr(a, "is_tumor", False)]
    ticketed = [a for a in followers if t_mode != "none" and a.enter_time < 0]
    follower_stats = {
        "mobilized": sum(getattr(a, "is_tumor", False) for a in agents) if collusion else 0,
        "active": len(followers),
        "ticketed": len(ticketed),
        "back": sum(a.enter_time >= 0 for a in followers) if t_mode != "none" else 0,
        "position_sum": sum(i for i, a in enumerate(pending, 1) if getattr(a, "is_tumor", False)),
    }

    waitlist = Waitlist()
    current_time = 0.0
    pi = 0
    step = 0
    while (pi < len(pending) or not waitlist.is_empty()) and (not enforce_close or current_time < closing_time):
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
            if enforce_close:
                current_time = min(current_time, closing_time)
            continue
        if enforce_close and current_time + interaction > closing_time:
            current_time = closing_time
            break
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
            agent.departure_time = open_h + current_time / 60.0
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
        agent.failed_passes += int(total_this_turn == 0)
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

        if (not cfg.get("exit_on_failed_pass", False) or total_this_turn > 0) and \
           agent.still_wants() and can_progress and \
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
            agent.departure_time = open_h + current_time / 60.0

    if enforce_close:
        for agent in active_agents:
            if agent.departure_time is None:
                agent.departure_time = max(agent.physical_arrival, open_h + current_time / 60.0)
                agent.exited = True

    from src.secondary_market import run_secondary_market
    secondary = run_secondary_market(scalpers, consumers, cfg, rng=rng)
    return {"consumers": consumers, "scalpers": scalpers, "skus": skus,
            "final_clock": current_time, "active_rams": active_rams,
            "secondary_market": secondary, "queue_buildup": queue_series,
            "service_order": [a.agent_id for a in pending], "config": cfg,
            "followers": follower_stats}
