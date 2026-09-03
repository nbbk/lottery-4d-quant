from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class DrawVector:
    issue: str
    draw_date: date
    digits: tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class RankedCandidate:
    candidate: str
    rank: int
    probability: float
