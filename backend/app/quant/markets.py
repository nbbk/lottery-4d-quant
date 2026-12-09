from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from app.core.enums import MARKET_SPACE_SIZE, MarketMask
from app.quant.types import RankedCandidate


@dataclass(frozen=True, slots=True)
class MarketView:
    mask: MarketMask
    market: str
    values: np.ndarray
    labels: tuple[str, ...]
    actual_index: int
    candidate_space: int


def _labels_for(mask: MarketMask) -> tuple[str, ...]:
    if mask == MarketMask.HT:
        return tuple(f"{a}XX{d}" for a in range(10) for d in range(10))
    if mask == MarketMask.T123:
        return tuple(f"{a}{b}{c}X" for a in range(10) for b in range(10) for c in range(10))
    if mask == MarketMask.T124:
        return tuple(f"{a}{b}X{d}" for a in range(10) for b in range(10) for d in range(10))
    if mask == MarketMask.T134:
        return tuple(f"{a}X{c}{d}" for a in range(10) for c in range(10) for d in range(10))
    if mask == MarketMask.T234:
        return tuple(f"X{b}{c}{d}" for b in range(10) for c in range(10) for d in range(10))
    if mask == MarketMask.EXACT4:
        return tuple(f"{value:04d}" for value in range(10_000))
    raise ValueError(f"Unknown mask: {mask}")


LABELS = {mask: _labels_for(mask) for mask in MarketMask}


def _actual_index(mask: MarketMask, digits: tuple[int, int, int, int]) -> int:
    a, b, c, d = digits
    if mask == MarketMask.HT:
        return a * 10 + d
    if mask == MarketMask.T123:
        return a * 100 + b * 10 + c
    if mask == MarketMask.T124:
        return a * 100 + b * 10 + d
    if mask == MarketMask.T134:
        return a * 100 + c * 10 + d
    if mask == MarketMask.T234:
        return b * 100 + c * 10 + d
    if mask == MarketMask.EXACT4:
        return a * 1000 + b * 100 + c * 10 + d
    raise ValueError(f"Unknown mask: {mask}")


def market_probabilities(probability_grid: np.ndarray) -> dict[MarketMask, np.ndarray]:
    if probability_grid.shape != (10, 10, 10, 10):
        raise ValueError("Expected a 10x10x10x10 probability grid")
    if not np.isclose(probability_grid.sum(), 1.0, atol=1e-10):
        raise ValueError("Probability grid must sum to one")

    return {
        MarketMask.HT: probability_grid.sum(axis=(1, 2)).reshape(-1),
        MarketMask.T123: probability_grid.sum(axis=3).reshape(-1),
        MarketMask.T124: probability_grid.sum(axis=2).reshape(-1),
        MarketMask.T134: probability_grid.sum(axis=1).reshape(-1),
        MarketMask.T234: probability_grid.sum(axis=0).reshape(-1),
        MarketMask.EXACT4: probability_grid.reshape(-1),
    }


def market_views(
    probability_grid: np.ndarray, digits: tuple[int, int, int, int],
) -> Iterable[MarketView]:
    for mask, values in market_probabilities(probability_grid).items():
        market = (
            "head_tail"
            if mask == MarketMask.HT
            else "exact4"
            if mask == MarketMask.EXACT4
            else "triple"
        )
        yield MarketView(
            mask=mask,
            market=market,
            values=values,
            labels=LABELS[mask],
            actual_index=_actual_index(mask, digits),
            candidate_space=MARKET_SPACE_SIZE[mask],
        )


def top_ranked(
    values: np.ndarray,
    labels: tuple[str, ...],
    max_k: int,
) -> list[RankedCandidate]:
    max_k = min(max_k, values.size)
    if max_k <= 0:
        return []

    # Stable deterministic ordering: probability descending, then numeric label index.
    indices = np.arange(values.size)
    ordered = np.lexsort((indices, -values))[:max_k]
    return [
        RankedCandidate(
            candidate=labels[int(index)],
            rank=rank,
            probability=float(values[int(index)]),
        )
        for rank, index in enumerate(ordered, start=1)
    ]


def actual_rank(values: np.ndarray, actual_index: int) -> int:
    actual_value = values[actual_index]
    indices = np.arange(values.size)
    better = int(np.count_nonzero(values > actual_value))
    equal_before = int(np.count_nonzero((values == actual_value) & (indices < actual_index)))
    return better + equal_before + 1


def actual_candidate(mask: MarketMask, digits: tuple[int, int, int, int]) -> str:
    return LABELS[mask][_actual_index(mask, digits)]


def baseline_probability(mask: MarketMask, k: int) -> float:
    return min(k, MARKET_SPACE_SIZE[mask]) / MARKET_SPACE_SIZE[mask]
