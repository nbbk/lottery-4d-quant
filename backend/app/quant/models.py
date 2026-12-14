from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

import numpy as np

from app.core.enums import ENSEMBLE_MIN_TRAIN, ModelName
from app.quant.types import DrawVector

_EPS = 1e-15


def _optional_window(parameters: dict[str, Any]) -> int | None:
    window = int(parameters.get("window", 0))
    if window < 0:
        raise ValueError("window must be zero or a positive integer")
    return window or None


def _validated_matrix(draws: Sequence[DrawVector], window: int | None = None) -> np.ndarray:
    selected = draws[-window:] if window and window > 0 else draws
    if not selected:
        raise ValueError("At least one historical draw is required")
    matrix = np.asarray([draw.digits for draw in selected], dtype=np.int16)
    if matrix.ndim != 2 or matrix.shape[1] != 4:
        raise ValueError("Historical draw matrix must have shape (n, 4)")
    if np.any((matrix < 0) | (matrix > 9)):
        raise ValueError("Every position digit must be between 0 and 9")
    return matrix


def _position_probabilities(
    matrix: np.ndarray,
    alpha: float,
    weights: np.ndarray,
) -> np.ndarray:
    probabilities = np.empty((4, 10), dtype=np.float64)
    total_weight = float(weights.sum())
    for position in range(4):
        counts = np.bincount(
            matrix[:, position], weights=weights, minlength=10
        ).astype(np.float64)
        probabilities[position] = (counts + alpha) / (total_weight + 10.0 * alpha)
    return probabilities


def _outer_grid(position_probabilities: np.ndarray) -> np.ndarray:
    grid = np.einsum(
        "i,j,k,l->ijkl",
        position_probabilities[0],
        position_probabilities[1],
        position_probabilities[2],
        position_probabilities[3],
    )
    return grid / grid.sum()


def uniform_distribution(
    _draws: Sequence[DrawVector],
    _parameters: dict[str, Any] | None = None,
) -> np.ndarray:
    return np.full((10, 10, 10, 10), 1.0 / 10_000.0, dtype=np.float64)


def bayesian_position_distribution(
    draws: Sequence[DrawVector],
    parameters: dict[str, Any] | None = None,
) -> np.ndarray:
    params = parameters or {}
    alpha = float(params.get("alpha", 1.0))
    window = _optional_window(params)
    if alpha <= 0:
        raise ValueError("alpha must be greater than zero")
    matrix = _validated_matrix(draws, window)
    weights = np.ones(matrix.shape[0], dtype=np.float64)
    return _outer_grid(_position_probabilities(matrix, alpha, weights))


def decay_position_distribution(
    draws: Sequence[DrawVector],
    parameters: dict[str, Any] | None = None,
) -> np.ndarray:
    params = parameters or {}
    alpha = float(params.get("alpha", 1.0))
    half_life = float(params.get("half_life", 120.0))
    window = _optional_window(params)
    if alpha <= 0 or half_life <= 0:
        raise ValueError("alpha and half_life must be greater than zero")
    matrix = _validated_matrix(draws, window)
    ages = np.arange(matrix.shape[0] - 1, -1, -1, dtype=np.float64)
    weights = np.power(0.5, ages / half_life)
    return _outer_grid(_position_probabilities(matrix, alpha, weights))


def pairwise_bayesian_distribution(
    draws: Sequence[DrawVector],
    parameters: dict[str, Any] | None = None,
) -> np.ndarray:
    params = parameters or {}
    alpha = float(params.get("alpha", 1.0))
    pair_alpha = float(params.get("pair_alpha", 2.0))
    pair_weight = float(params.get("pair_weight", 0.20))
    half_life = float(params.get("half_life", 0.0))
    window = _optional_window(params)
    if alpha <= 0 or pair_alpha <= 0:
        raise ValueError("alpha and pair_alpha must be greater than zero")
    if half_life < 0:
        raise ValueError("half_life must be zero or greater")
    if not 0.0 <= pair_weight <= 1.0:
        raise ValueError("pair_weight must be between zero and one")

    matrix = _validated_matrix(draws, window)
    if half_life > 0:
        ages = np.arange(matrix.shape[0] - 1, -1, -1, dtype=np.float64)
        weights = np.power(0.5, ages / half_life)
    else:
        weights = np.ones(matrix.shape[0], dtype=np.float64)

    unary = _position_probabilities(matrix, alpha, weights)
    score = _outer_grid(unary)
    total_weight = float(weights.sum())
    pairs = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))

    for left, right in pairs:
        joint_counts = np.zeros((10, 10), dtype=np.float64)
        np.add.at(joint_counts, (matrix[:, left], matrix[:, right]), weights)
        joint = (joint_counts + pair_alpha) / (total_weight + 100.0 * pair_alpha)
        independence = np.outer(unary[left], unary[right])
        ratio = np.maximum(joint, _EPS) / np.maximum(independence, _EPS)
        correction = np.power(ratio, pair_weight)
        shape = [1, 1, 1, 1]
        shape[left] = 10
        shape[right] = 10
        score *= correction.reshape(shape)

    score = np.maximum(score, _EPS)
    return score / score.sum()


def build_distribution(
    model_name: str | ModelName,
    draws: Sequence[DrawVector],
    parameters: dict[str, Any] | None = None,
) -> np.ndarray:
    name = ModelName(model_name)
    if name == ModelName.UNIFORM:
        grid = uniform_distribution(draws, parameters)
    elif name == ModelName.BAYESIAN_POSITION:
        grid = bayesian_position_distribution(draws, parameters)
    elif name == ModelName.DECAY_POSITION:
        grid = decay_position_distribution(draws, parameters)
    elif name == ModelName.PAIRWISE_BAYESIAN:
        grid = pairwise_bayesian_distribution(draws, parameters)
    else:  # pragma: no cover
        raise ValueError(f"Unsupported model: {name}")

    if grid.shape != (10, 10, 10, 10):
        raise ValueError("Probability model returned an invalid shape")
    if not np.isfinite(grid).all() or np.any(grid < 0):
        raise ValueError("Probability model returned invalid values")
    total = float(grid.sum())
    if total <= 0:
        raise ValueError("Probability model returned zero total mass")
    return grid / total


def ensemble_mean(grids: Sequence[np.ndarray]) -> np.ndarray:
    """Average the four normalized 4D grids before any projection or ranking."""
    if len(grids) != 4:
        raise ValueError("综合四种模型需要四份概率分布。")
    return np.mean(grids, axis=0)


def walk_forward_components(
    draws: Sequence[DrawVector], target_indices: Sequence[int],
) -> Iterator[tuple[np.ndarray, ...]]:
    if any(index < ENSEMBLE_MIN_TRAIN for index in target_indices):
        raise ValueError("综合四种模型至少需要 100 期训练数据。")
    streams = [walk_forward_distributions(m, draws, target_indices, {}) for m in ModelName]
    yield from zip(*streams, strict=True)


def walk_forward_distributions(
    model_name: str,
    draws: Sequence[DrawVector],
    target_indices: Sequence[int],
    parameters: dict[str, Any],
) -> Iterator[np.ndarray]:
    """Yield distributions for increasing indices before reading each target."""
    if model_name == "ensemble":
        if parameters:
            raise ValueError("综合四种模型固定使用默认参数。")
        for grids in walk_forward_components(draws, target_indices):
            yield ensemble_mean(grids)
        return
    if model_name == ModelName.UNIFORM:
        grid = build_distribution(model_name, (), parameters)
        for _ in target_indices:
            yield grid
        return
    if model_name != ModelName.BAYESIAN_POSITION:
        for target in target_indices:
            yield build_distribution(model_name, draws[:target], parameters)
        return

    alpha = float(parameters.get("alpha", 1.0))
    window = _optional_window(parameters)
    if not np.isfinite(alpha) or alpha <= 0:
        raise ValueError("alpha must be finite and greater than zero")
    matrix = _validated_matrix(draws)
    positions = np.arange(4)
    active_start = active_end = 0
    counts = np.zeros((4, 10), dtype=np.float64)
    for target in target_indices:
        start = max(0, target - window) if window else 0
        for index in range(active_start, min(start, active_end)):
            counts[positions, matrix[index]] -= 1
        for index in range(max(active_end, start), target):
            counts[positions, matrix[index]] += 1
        active_start, active_end = start, target
        probabilities = (counts + alpha) / ((target - start) + 10.0 * alpha)
        grid = _outer_grid(probabilities)
        yield grid / grid.sum()
