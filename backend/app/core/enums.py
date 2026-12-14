from collections.abc import Sequence
from enum import StrEnum
from typing import Literal


class Game(StrEnum):
    P5 = "p5"
    QXC = "qxc"


class CollectorMode(StrEnum):
    RECENT = "recent"
    FULL = "full"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ModelName(StrEnum):
    UNIFORM = "uniform"
    BAYESIAN_POSITION = "bayesian_position"
    DECAY_POSITION = "decay_position"
    PAIRWISE_BAYESIAN = "pairwise_bayesian"


# Keep the ensemble outside ModelName: iteration defines its four components.
ProbabilityModel = ModelName | Literal["ensemble"]
ENSEMBLE_MIN_TRAIN = 100


class MarketMask(StrEnum):
    HT = "HT"
    T123 = "T123"
    T124 = "T124"
    T134 = "T134"
    T234 = "T234"
    EXACT4 = "EXACT4"


DEFAULT_K_VALUES: tuple[int, ...] = (1, 3, 6, 9, 18, 36, 72)
EXACT4_EXTRA = (128, 256, 512, 1024)
ALL_K_VALUES = DEFAULT_K_VALUES + EXACT4_EXTRA


def market_tiers(
    mask: MarketMask, requested: Sequence[int] = ALL_K_VALUES,
) -> tuple[int, ...]:
    """The four extended tiers are exclusive to the 10,000-code space."""
    if mask == MarketMask.EXACT4:
        return tuple(requested)
    return tuple(k for k in requested if k not in EXACT4_EXTRA)


MARKET_SPACE_SIZE: dict[MarketMask, int] = {
    MarketMask.HT: 100,
    MarketMask.T123: 1000,
    MarketMask.T124: 1000,
    MarketMask.T134: 1000,
    MarketMask.T234: 1000,
    MarketMask.EXACT4: 10000,
}
