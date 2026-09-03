import numpy as np
import pytest

from app.core.enums import MarketMask
from app.quant.markets import actual_candidate, actual_rank, market_views, top_ranked


def test_market_spaces_and_probability_mass() -> None:
    grid = np.full((10, 10, 10, 10), 1 / 10_000)
    views = {view.mask: view for view in market_views(grid, (4, 1, 7, 4))}
    assert views[MarketMask.HT].candidate_space == 100
    assert views[MarketMask.T123].candidate_space == 1000
    assert views[MarketMask.T124].candidate_space == 1000
    assert views[MarketMask.T134].candidate_space == 1000
    assert views[MarketMask.T234].candidate_space == 1000
    assert views[MarketMask.EXACT4].candidate_space == 10_000
    for view in views.values():
        assert float(view.values.sum()) == pytest.approx(1.0)


def test_candidate_labels_match_local_market_definitions() -> None:
    digits = (4, 1, 7, 4)
    assert actual_candidate(MarketMask.HT, digits) == "4XX4"
    assert actual_candidate(MarketMask.T123, digits) == "417X"
    assert actual_candidate(MarketMask.T124, digits) == "41X4"
    assert actual_candidate(MarketMask.T134, digits) == "4X74"
    assert actual_candidate(MarketMask.T234, digits) == "X174"
    assert actual_candidate(MarketMask.EXACT4, digits) == "4174"


def test_ties_are_ranked_deterministically_by_index() -> None:
    values = np.full(100, 0.01)
    labels = tuple(f"{a}XX{d}" for a in range(10) for d in range(10))
    ranking = top_ranked(values, labels, 3)
    assert [item.candidate for item in ranking] == ["0XX0", "0XX1", "0XX2"]
    assert actual_rank(values, 42) == 43
