from datetime import date, timedelta

import numpy as np
import pytest

from app.quant.models import build_distribution
from app.quant.types import DrawVector


def draws(count: int = 240) -> list[DrawVector]:
    start = date(2020, 1, 1)
    return [
        DrawVector(
            issue=f"{index:04d}",
            draw_date=start + timedelta(days=index),
            digits=(index % 10, (index * 3) % 10, (index * 7) % 10, (index * 9) % 10),
        )
        for index in range(count)
    ]


@pytest.mark.parametrize(
    "model_name,parameters",
    [
        ("uniform", {}),
        ("bayesian_position", {"alpha": 1.0}),
        ("decay_position", {"alpha": 1.0, "half_life": 60}),
        (
            "pairwise_bayesian",
            {"alpha": 1.0, "pair_alpha": 2.0, "pair_weight": 0.2},
        ),
    ],
)
def test_distribution_is_normalized(model_name: str, parameters: dict) -> None:
    grid = build_distribution(model_name, draws(), parameters)
    assert grid.shape == (10, 10, 10, 10)
    assert np.isfinite(grid).all()
    assert (grid >= 0).all()
    assert float(grid.sum()) == pytest.approx(1.0)


def test_uniform_distribution_is_exactly_flat() -> None:
    grid = build_distribution("uniform", [], {})
    assert np.unique(grid).tolist() == [pytest.approx(0.0001)]


def test_bayesian_model_retains_positive_mass_for_unseen_digits() -> None:
    repeated = [
        DrawVector(str(index), date(2020, 1, 1), (7, 7, 7, 7))
        for index in range(100)
    ]
    grid = build_distribution("bayesian_position", repeated, {"alpha": 1.0})
    assert grid[7, 7, 7, 7] > grid[0, 0, 0, 0] > 0


def test_invalid_parameters_are_rejected() -> None:
    with pytest.raises(ValueError):
        build_distribution("decay_position", draws(), {"half_life": 0})
    with pytest.raises(ValueError):
        build_distribution("pairwise_bayesian", draws(), {"pair_weight": 1.5})
    with pytest.raises(ValueError):
        build_distribution("bayesian_position", draws(), {"window": -1})
    with pytest.raises(ValueError):
        build_distribution("pairwise_bayesian", draws(), {"half_life": -1})
