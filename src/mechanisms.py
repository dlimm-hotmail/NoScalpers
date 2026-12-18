from src.config import SINGLES_PRICE
from src.types import Agent


COUPON_ELIGIBLE_SKUS = {"UPC", "ETB", "Bundle", "Tin"}


def authority_multiplier(agent: Agent, cfg: dict) -> int:
    if cfg.get("parent_child_authority", True) and agent.party_size >= 2:
        return 2
    return 1


def turn_cap(agent: Agent, cfg: dict) -> float:
    if not cfg.get("spend_cap_enabled", False):
        return 10 ** 12
    return float(cfg["spend_cap_dollars"]) * authority_multiplier(agent, cfg)


def _cap_value(cfg: dict, sku_id: str) -> int:
    """Read a per-SKU cap that may be a dict (per-SKU) or a scalar (uniform)."""
    lim = cfg.get("per_sku_qty_limit", {})
    if isinstance(lim, dict):
        return int(lim.get(sku_id, 10 ** 9))
    return int(lim)


def turn_max_for_sku(agent: Agent, sku_id: str, cfg: dict) -> int:
    """Per-SKU per-turn cap (dict-aware). Called inside the SKU loop."""
    if not cfg.get("per_sku_qty_limit_enabled", False):
        return 10 ** 9
    return _cap_value(cfg, sku_id) * authority_multiplier(agent, cfg)


def turn_max_per_sku(agent: Agent, cfg: dict) -> int:
    """Back-compat fallback: max across all SKUs, so a dict never crashes it."""
    if not cfg.get("per_sku_qty_limit_enabled", False):
        return 10 ** 9
    lim = cfg.get("per_sku_qty_limit", {})
    if isinstance(lim, dict):
        return max(lim.values()) * authority_multiplier(agent, cfg)
    return int(lim) * authority_multiplier(agent, cfg)


def per_sku_limit(agent: Agent, cfg: dict) -> int:
    """Back-compat fallback: max across SKUs (dict-aware, never crashes)."""
    if not cfg.get("per_sku_qty_limit_enabled", False):
        return 10 ** 9
    lim = cfg.get("per_sku_qty_limit", {})
    if isinstance(lim, dict):
        return max(lim.values())
    return int(lim)


def total_qty_limit(agent: Agent, cfg: dict) -> int:
    if not cfg.get("total_qty_limit_enabled", False):
        return 10 ** 9
    return int(cfg.get("total_qty_limit", 10 ** 9)) * authority_multiplier(agent, cfg)


def min_cooloff_wait(agent: Agent, cfg: dict) -> float:
    if not cfg.get("cooldown_enabled", False):
        return 0.0
    increment = float(cfg.get("timeout_increment_minutes", 10))
    turn = agent.turns_completed
    if turn == 0:
        return 0.0
    return increment * turn


def timeout_wait_for_nth_item(item_number: int, free_allowance: int,
                              increment: float) -> float:
    if item_number <= free_allowance:
        return 0.0
    return (item_number - free_allowance) * increment


def next_unit_price_and_limit(agent: Agent, sku_id: str, base_msrp: float,
                              cfg: dict) -> tuple[float, int]:
    """Return (marginal_unit_price, max_units_at_this_tier) for the agent's next purchase."""
    if sku_id == "Single":
        return SINGLES_PRICE, 10 ** 9
    exempt_skus = cfg.get("app_coupon_exempt_skus", ())
    if (not cfg.get("app_coupon_enabled", False)
            or sku_id not in COUPON_ELIGIBLE_SKUS or sku_id in exempt_skus):
        return base_msrp, 10 ** 9

    # ID-verified account rule: strictly 1x per verified account (no physical headcount multiplier)
    n_coupon = int(cfg.get("app_coupon_qty_n", 1))
    m_total = int(cfg.get("app_coupon_max_qty_m", n_coupon + 2))
    already_bought = agent.items_purchased.get(sku_id, 0)

    if already_bought >= m_total:
        return base_msrp, 0

    if already_bought < n_coupon:
        # Tier 1: 50% off a 100% markup -> 1.0x MSRP
        shelf = base_msrp * float(cfg.get("app_coupon_markup_mult", 2.0))
        tier1_price = shelf * (1.0 - float(cfg.get("app_coupon_discount_pct", 0.50)))
        return tier1_price, min(n_coupon, m_total) - already_bought

    # Tier 2: Full markup for units N+1 .. M (marginal decision per unit)
    tier2_price = base_msrp * float(cfg.get("app_coupon_markup_mult", 2.0))

    if agent.agent_type == "consumer":
        if tier2_price > agent.desperation_price.get(sku_id, 0.0):
            return tier2_price, 0
    else:
        # Marginal check: scalper only buys if this specific unit yields positive net profit
        expected_resale = base_msrp * (1.0 + agent.markup)
        if cfg.get("fee_based_tier2", False):
            net_resale = expected_resale * (1.0 - float(cfg.get("fee_rate", 0.13)))
        else:
            net_resale = expected_resale - float(cfg.get("scalper_transaction_cost", 8.0))
        if net_resale - tier2_price <= 0.0:
            return tier2_price, 0

    return tier2_price, m_total - already_bought
