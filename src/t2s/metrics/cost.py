"""Turns token counts into dollars using config/model_prices.yaml."""
from __future__ import annotations

import fnmatch
import logging
from functools import lru_cache
from pathlib import Path

import yaml

from t2s.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def load_prices(path: str | None = None) -> dict[str, tuple[float, float]]:
    p = Path(path or get_settings().prices_path)
    if not p.exists():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {k: (float(v[0]), float(v[1])) for k, v in (data.get("models") or {}).items()}


def price_for(model: str) -> tuple[float, float] | None:
    prices = load_prices()
    if model in prices:
        return prices[model]
    bare = model.split("/", 1)[-1]
    if bare in prices:
        return prices[bare]
    for pattern, price in prices.items():
        if fnmatch.fnmatch(model, pattern):
            return price
    return None


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price = price_for(model)
    if price is None:
        log.warning("No price for model %s in model_prices.yaml; reporting cost 0", model)
        return 0.0
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000
