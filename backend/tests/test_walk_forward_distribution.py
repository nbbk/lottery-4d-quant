from datetime import date, timedelta

import numpy as np
import pytest

from app.quant.models import build_distribution, walk_forward_distributions
from app.quant.types import DrawVector


@pytest.mark.parametrize("window", [0, 5, 30])
def test_rolling_counts_match_original_distribution(window: int) -> None:
    rng = np.random.default_rng(17)
    start = date(2024, 1, 1)
    draws = [
        DrawVector(str(i), start + timedelta(days=i), tuple(map(int, row)))
        for i, row in enumerate(rng.integers(0, 10, size=(60, 4)))
    ]
    targets = [11, 12, 24, 26, 59]
    params = {"window": window, "alpha": 0.75}
    optimized = walk_forward_distributions("bayesian_position", draws, targets, params)
    for index, distribution in zip(targets, optimized, strict=True):
        original = build_distribution("bayesian_position", draws[:index], params)
        np.testing.assert_array_equal(distribution, original)
