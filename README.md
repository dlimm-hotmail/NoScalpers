# StopScalpers — Single-Store Scalping Policy Simulation

A Monte Carlo simulation of one retail store's in-store sales process for
Pokémon TCG collectibles. Tests how operational policies (per-SKU caps,
escalating cooldowns, ticket lotteries, collusion/parasite injection) affect
the allocation of scarce inventory between legitimate consumers and scalper
networks.

**Core thesis (the Naples principle):** The goal is not to eliminate scalpers.
The goal is to make this store a less attractive target than the store next
door. Every mechanism shifts the scalper's marginal profit-per-hour-of-effort
curve downward until it falls below the scalper's opportunity cost, causing
the network to rationally relocate. The consequence: this store's consumers
receive a higher share of inventory.

The mechanism is behavior-proportional, not person-targeted. A collector
wanting 3 items never encounters the friction. A scalper wanting 100 items
re-enters the queue 34 times and drowns in cooldown. Nobody is labeled.
Nobody is judged. The duck walks, and the walk costs time proportional to
how many people you displace.

---

## Quick Start

    pip install numpy matplotlib pyyaml pytest
    python run_grid.py          # all 9 scenarios × 30 seeds, prints table
    python main.py config/scenarios/S2_timeout.yaml   # single scenario
    pytest -q                   # unit + integration tests

---

## The 9-Cell Grid

Two axes: **ticket mode** (how agents enter the queue) × **limit mode**
(how much they can buy per turn). Each cell is a scenario file in
`config/scenarios/`.

|  | No limit | Per-SKU cap + cooldown | Dollar cap ($270) |
|---|---|---|---|
| **No ticketing (FIFO)** | S1: true baseline | S2: timeout only | S3: cap only |
| **No ticketing + collusion** | S4: parasite baseline | S5: timeout vs collusion | S6: cap vs collusion |
| **Random lottery ticketing** | S7: lottery only | S8: recommended policy | S9: lottery + cap |

**S1** is the honest baseline: nothing. A scalper who camps at 1am walks in
at 9:05 and buys 100 ETBs before anyone else touches a register.

**S8** is the recommended policy: per-SKU cap of 3 with escalating cooldown
(10, 20, 30… min between turns) + random lottery ticketing. This is the
Pareto knee.

---

## Mechanisms (toggleable via config)

### Per-SKU Cap + Escalating Cooldown ("the timeout")
- Max 3 units of any SKU per turn (×2 for 2-person parties).
- Between turns, the agent must wait: 10 min after turn 1, 20 min after
  turn 2, 30 min after turn 3, etc.
- During cooldown the agent is NOT at the register. The line keeps moving.
- The agent keeps its queue position; a timer gates when it can be served.
- A consumer wanting ≤3 of a SKU never re-enters. Friction = zero.
- A scalper wanting 100 of a SKU re-enters ~34 times. Friction = days.
- This is the duck rule: the behavior pattern triggers the cost, not the label.

### Dollar Cap ($X per turn)
- Caps total spend per turn across all SKUs. ×2 for 2-person parties.
- Structurally slack when a per-SKU cap is also active (they overlap).
- Useful only as a fallback when no per-SKU cap exists.

### Ticket / Queue Discipline
- `arrival`: pure FIFO. No ticket event. First come, first served.
- `random_time`: a single ticket-distribution event at a random time.
  Only agents present at that moment get queue positions.
- `waves`: 2–4 ticket events at random times.
- `sequential`: within an event, positions follow arrival order.
- `random`: within an event, positions are a random permutation.

### Collusion / Parasite Injection
- `collusion_enabled: true` groups scalper recruits by arrival proximity.
- Each group member gets the earliest member's queue position.
- Models "join their friend who's been camping all night."
- Consumers are unaffected. Only scalper recruits are regrouped.

### Parent-Child 2× Authority
- A party with a child gets 2× the per-SKU cap and 2× the dollar cap.
- The child's patience (60–120 min) is the natural enforcement.
- The store never verifies the relationship. Two IDs = 2× authority.
- A scalper cannot exploit this because no real scalper brings a child
  into a store for 5 hours.

---

## Key Findings (from the 9-cell grid, 30 seeds each)

1. **The timeout is the mechanism that works.** Per-SKU cap of 3 + escalating
   cooldown cuts scalper share ~30% with near-zero consumer cost.
2. **The dollar cap is structurally slack** when a per-SKU cap is active.
   They overlap. The cap alone hurts consumers (forces re-entries) without
   limiting scalper extraction.
3. **Tickets change position, not quantity.** Lottery ticketing alone does
   nothing to scalper share. It is a multiplier on the timeout, not a
   standalone mechanism.
4. **The timeout survives collusion.** S5 ≈ S2: teleporting scalpers to the
   front doesn't defeat the cooldown, because the cooldown is per-turn and
   position-independent.
5. **The lottery restores what collusion took away** when combined with the
   timeout. S8 beats S5 because the random shuffle disrupts coordination.
6. **S1 (true baseline) is much worse than previously measured.** The earlier
   "no_mechanism" was actually "sequential FIFO + no cap," which already had
   some structure. The true baseline (no ticketing, no limits, no cooldown)
   shows scalpers extracting 3× more.

---

## Known Limitations

- **Coordinated networks.** The mechanism does not detect or prevent N
  distinct people with N distinct IDs each buying their vector. The network's
  ceiling is bounded by its own coordination cost, not by store enforcement.
- **The couple loophole.** Two IDs at one register = 2× authority. A couple
  buying 6 items is indistinguishable from a scalper couple. Not modeled.
  The mechanism is calibrated against the 100-unit pathological case.
- **Single store, single period.** No multi-store competition or multi-period
  policy learning. The alternative store is a scalar parameter (22 u/hr).
- **No online channel.** Bots, API scalping, online ticketing are out of scope.
- **No employee judgment.** The store does not ask "are you with the
  scalpers?" Enforcement is purely mechanical: IDs, spend, turns, cooldown.
- **Calibration.** Demand tables, markup distributions, velocity parameters,
  and arrival distributions are placeholders. Real data from line
  observations and scalper Discord posts would tighten these.
- **Patience-as-ROI is parked.** Consumer patience is currently a flat draw.
  It should vary with arrival time and remaining inventory at arrival.
  Needs a shadow-inventory pass. Not yet wired.

---

## File Structure

    config/
      base.yaml                    # all defaults; edit here for global changes
      scenarios/
        S1_no_limit.yaml           # true baseline: nothing
        S2_timeout.yaml            # per-SKU cap + cooldown, FIFO
        S3_cap.yaml                # dollar cap only, FIFO
        S4_collusion_no_limit.yaml # parasite baseline
        S5_collusion_timeout.yaml  # timeout vs collusion
        S6_collusion_cap.yaml      # cap vs collusion
        S7_lottery_no_limit.yaml   # lottery only (no limits)
        S8_lottery_timeout.yaml    # RECOMMENDED: lottery + timeout
        S9_lottery_cap.yaml        # lottery + cap
    src/
      __init__.py
      types.py                     # Agent, Sku, TurnConstraint dataclasses
      config.py                    # YAML loader, DEFAULTS, validation
      distributions.py             # arrival, demand, markup, patience sampling
      waitlist.py                  # persistent position-ordered queue with
                                   #   per-agent serve timer (gate model)
      mechanisms.py                # cap, timeout, qty limits, 2× authority,
                                   #   cooldown — each is a constraint function
      scalper_behavior.py          # BehaviorA (margin-calculating solo),
                                   #   BehaviorB/C stubs, categorical draw
      scalper_network.py           # acquisition rate curve, displacement
      secondary_market.py          # post-store scalper→consumer matching
      simulation.py                # main loop, run_one, collusion regroup
      metrics.py                   # fulfillment, friction, extraction
      frontier.py                  # Pareto construction
      sweep.py                     # parameter grid runner
      viz.py                       # headless PNG plots
    tests/
      test_waitlist.py             # FIFO, re-entry, empty queue, gate
      test_mechanisms.py           # cap, timeout, 2× authority in isolation
      test_integration.py          # end-to-end: thesis holds across seeds
    run_grid.py                    # runs all 9 scenarios, prints table
    main.py                        # single-scenario entry point
    README.md

---

## How to Add a New Mechanism

1. Add a constraint function in `src/mechanisms.py`. It takes
   `(agent, sku, turn_state, config)` and returns a `TurnConstraint`
   (max_qty, additional_wait_min).
2. Add a config toggle in `base.yaml` (e.g. `my_mechanism_enabled: false`).
3. Call it from the turn loop in `simulation.py`. The loop intersects all
   enabled constraints. No structural changes needed.
4. Add a scenario file that enables it.
5. Add a test in `tests/test_mechanisms.py`.

The simulation loop is mechanism-agnostic. Toggling a mechanism is setting
a flag. This is the design constraint from the spec.

---

## How to Calibrate

The placeholder distributions (arrival times, desired vectors, markups,
velocity) should be replaced with observed data:

- **Arrival:** time-stamp line positions at 1am, 3am, 5am, 7am, 8am, 9am
  at a real release. Fit a mixture distribution (hardcore cluster + general
  cluster).
- **Desired vectors:** count basket sizes at the front and back of the line.
- **Markups / velocity:** scrape eBay/Mercari time-to-sale and realized
  markup per SKU from the scalper Discord.
- **Sell-through ceilings:** ask scalpers in the Discord how many they
  typically move before $/hr collapses.

Replace the placeholder tables in `src/distributions.py` and the
`scalper_sell_through` block in `base.yaml`.

---

## What's Next

1. **Behavior B** — the co-op/Costco credit pool where recruits share
   inventory and a coordinator absorbs friction. Designed to challenge
   the timeout.
2. **Behavior C** — opportunistic/impulse decoy. Easy. Keeps the model
   honest.
3. **Behavior mix sweep** — vary the A/B/C weights and see how robust the
   timeout is to the network adapting its composition.
4. **Patience-as-ROI** — wire consumer patience to remaining inventory at
   arrival. One shadow-inventory pass.
5. **Wave ticketing** — the 7th ticket mode. Valid design (no consumer
   friction; only scalpers pay the "hold tickets across waves" cost).
   Parked until the 9-cell grid is validated.
# Reproducibility update (December 2026)

Run the complete Table 1 and Table 2 comparison with:

```powershell
python generate_presentation_tables.py --skip-xlsx
python verify_reproducibility.py
python -m pytest -q
```

The evaluator runs seeds 0 through 29 for each of 14 attribution policies
(including `Coupon1_Max2_Seq`), all five menu components, and the combined menu:
600 simulations. It writes `presentation_raw_30seeds.csv` and
`presentation_raw_30seeds.json` (each run's configuration, metrics, trades, and
queue series), `presentation_tables_30seeds.json`, and matching Markdown and
LaTeX tables. Source SHA-256 hashes and Python/NumPy versions are included.
`verify_reproducibility.py` replays all 600 runs and checks exact trades, queue
series, metrics, source hashes, and summary means. Omitting `--skip-xlsx` retains
the existing optional XLSX export; the checked-in older workbook is not the
authoritative output of the skip-XLSX run.

The combined menu draws M1/M2/M3/M4/M5 with probabilities
25%/25%/20%/15%/15%, giving 50% Sequential / 35% Waves / 15% Random.
These are sampling probabilities, not quotas: 30 runs cannot realize 35% or
15% exactly. Actual selected-option counts are saved in metadata.

### Definitions and assumptions

- Stage 2 clears at 16:00 using the run's RNG. Each SKU has a lowest-ask book.
  Each buyer can buy one unit per SKU per wave, with a fresh uniform shuffle in
  each wave. WTP and the budget left after retail and prior resale purchases
  must both cover the ask. Secondary holdings and remaining demand are separate
  from retail holdings, so primary-allocation metrics retain their meaning.
- After wave 1, each unsold ask above the public minimum reprices independently
  with probability 0.80 to `max(cost / (1 - fee_rate), public_minimum - 1.00)`.
  The public minimum is frozen for the repricing round. The book is re-sorted
  for wave 2. Metric reads return the already-cleared result.
- `fee_rate: 0.13` is an explicit, configurable modeling assumption, not a
  measured platform rate. `reprice_prob` and `undercut_step` are configurable.
  Realized seller profit is `ask * (1 - fee_rate) - actual_acquisition_cost`;
  unsold inventory is excluded. The legacy flat `scalper_transaction_cost`
  remains in retail buying heuristics and is not subtracted again at resale.
- `Scalp$/Hr` is mean per-run aggregate realized seller profit divided by
  recorded scalper service/queue/cooldown hours. As before, those recorded hours
  exclude pre-opening waiting. `Units/Hr` is primary acquisition throughput.
  `vs Other%` is now explicitly the **dollar/hour index**, with OtherStore = 100,
  rather than the old units/hour index. Fulfill, ZeroRate, and ScalpShare describe
  primary retail allocation; fractions are printed on a 0-1 scale.
- Coupon `M` defaults to `N + 2`, supports explicit per-SKU ceilings such as
  `N=1, M=2`, and is enforced against cumulative purchases by the same agent
  identity across re-entry, without a party-size multiplier. Eligible SKUs
  share the scalar ceiling independently; Singles remain exempt. Existing
  pricing is preserved: the coupon discounts a 2x marked-up shelf price by 50%,
  so unit 1 costs 1x base price and unit 2 costs 2x base price.

### Independent arrivals and queue artifacts

Collector segments use independent Poisson counts per ten-minute slot with an
RNG stream independent of scalper/cohort generation. At the base population,
the default total rates per slot are 0.30 (01:00-03:00), 0.12 (03:00-05:00),
0.45 (05:00-07:00), and 2.50 (07:00-09:00), with the existing phase-specific
Hardcore/Enthusiast/Budget proportions. These are model assumptions; the new
morning rate replaces the old scalper-dependent "double the line" rule.
`collector_arrival_phases` can override rates and proportions.

The queue telemetry contains **six** named states: Scalper_Sentry,
Parasite_Shadow, Parasite_Corporeal, Hardcore, Enthusiast, Budget. Pre-04:00
sentries retain the existing 50% mobilization probability and bounded discrete
power-law cohort size 2-8 (exponent 1.8). Admitted cohort slots are reserved from
the sentry's arrival; for non-wave policies, physical arrivals are uniform over 08:30, 08:40,
08:50, and 09:00. In wave policies, parasites become corporeal at their actual
ticket arrival (after the 03:00 call for the 05:00 wave, or before the 07:00
wave), rather than waiting until 08:30. Shadow positions convert to corporeal positions without double
counting. Existing ticket-policy admission probabilities/eligibility are kept
in `ticket_arrival`, separate from physical `arrival_time`. No-ticket and
sequential cohorts retain the sentry's n+1 positions; lottery and wave policies
retain their respective ordering rules. Unrelated same-slot arrivals are
uniformly shuffled before stable chronological ordering.

`queue_buildup_1am_9am.csv` and `.json` contain the 49 baseline seed-0 snapshots;
`queue_composition_1am_9am.png` renders that exact series with hatched gray
shadows and dark charcoal bodies. Every evaluation run also stores its own
queue series in the raw JSON.

To generate a separate **30-seed average queue figure for every evaluated
scenario**, using those saved histories:

```powershell
python generate_queue_compositions.py
```

The `queue_compositions/` folder contains 20 scenario-named PNGs with matching
CSV/JSON files, plus a `manifest.json` recording the source-file hash and plot
definitions. Filenames follow
`queue_composition_<scenario>_30seed_mean_1am_9am.png`. Each of the 49 stacked
bars represents the arithmetic mean count of each category **present in the
queue at that timestamp**, from 01:00 through 09:00 inclusive, at ten-minute
intervals. Zero counts are included in the denominator of 30. These are counts,
not percentages or counts of new arrivals during each interval. Shadow spots
remain separate from physical customers. All scenario figures share the same
vertical scale. The combined-menu figure averages its 30 actual sampled runs.
After regenerating simulation results, rerun this command to refresh the plots.
The older root-level PNG remains the baseline seed-0 illustration.

### Sweep compatibility

The existing `main.py sweep`, `src.sweep.run_sweep`, and `num_runs`/`grid` YAML
schema remain supported. This checkout did not contain `run_sweep.py` or
`sweep_config.yaml`; compatible entry points are now provided:

```powershell
python run_sweep.py --config sweep_config.yaml --seeds 30 --output sweep_results.json
python run_sweep.py config/scenarios/sweep_grid.yaml --num-runs 2
```
