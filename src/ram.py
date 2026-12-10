from typing import Dict, List, Set, Tuple
import numpy as np


def _apply_lottery(rng: np.random.Generator, cfg: dict, params: dict) -> None:
    cfg["ticket_distribution_mode"] = "random_time"
    cfg["ticket_assignment"] = "random"


def _apply_spend_cap(rng: np.random.Generator, cfg: dict, params: dict) -> None:
    lo, hi = params.get("dollars_range", [150.0, 300.0])
    cfg["spend_cap_enabled"] = True
    cfg["spend_cap_dollars"] = float(rng.uniform(lo, hi))


def _apply_cooldown(rng: np.random.Generator, cfg: dict, params: dict) -> None:
    lo, hi = params.get("increment_range", [5.0, 20.0])
    cfg["cooldown_enabled"] = True
    cfg["timeout_increment_minutes"] = float(rng.uniform(lo, hi))


def _apply_per_sku_limit(rng: np.random.Generator, cfg: dict, params: dict) -> None:
    lo, hi = params.get("qty_range", [1, 3])
    cfg["per_sku_qty_limit_enabled"] = True
    cfg["per_sku_qty_limit"] = int(rng.integers(lo, hi + 1))


def _apply_total_qty_limit(rng: np.random.Generator, cfg: dict, params: dict) -> None:
    lo, hi = params.get("qty_range", [4, 10])
    cfg["total_qty_limit_enabled"] = True
    cfg["total_qty_limit"] = int(rng.integers(lo, hi + 1))


def _apply_app_coupon(rng: np.random.Generator, cfg: dict, params: dict) -> None:
    cfg["app_coupon_enabled"] = True
    cfg["app_coupon_markup_mult"] = float(params.get("markup_mult", 2.0))
    cfg["app_coupon_discount_pct"] = float(params.get("discount_pct", 0.50))
    cfg["app_coupon_qty_n"] = int(params.get("qty_n", 1))
    cfg["app_coupon_max_qty_m"] = int(params.get("max_qty_m", cfg["app_coupon_qty_n"] + 2))


RAM_REGISTRY = {
    "lottery": _apply_lottery,
    "spend_cap": _apply_spend_cap,
    "cooldown": _apply_cooldown,
    "per_sku_limit": _apply_per_sku_limit,
    "total_qty_limit": _apply_total_qty_limit,
    "app_coupon": _apply_app_coupon,
}


def sample_store_rams(cfg: dict, rng: np.random.Generator) -> Tuple[dict, List[str]]:
    """Draw n compatible RAMs at store opening and return (active_cfg, active_names)."""
    if not cfg.get("ram_enabled", False):
        return cfg, []

    active_cfg = dict(cfg)
    n = int(cfg.get("ram_n_active", 2))
    menu_cfg: Dict[str, dict] = cfg.get("ram_menu", {})
    excluded_pairs: Set[frozenset] = {
        frozenset(pair) for pair in cfg.get("ram_excluded_pairs", [])
    }

    candidates = [
        name for name, spec in menu_cfg.items()
        if spec.get("enabled", True) and name in RAM_REGISTRY
    ]
    if not candidates or n <= 0:
        return active_cfg, []

    rng.shuffle(candidates)
    chosen: List[str] = []
    for cand in candidates:
        if len(chosen) >= n:
            break
        if any(frozenset({cand, existing}) in excluded_pairs for existing in chosen):
            continue
        chosen.append(cand)
        RAM_REGISTRY[cand](rng, active_cfg, menu_cfg[cand])

    return active_cfg, chosen