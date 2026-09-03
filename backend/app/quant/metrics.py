from __future__ import annotations

from dataclasses import dataclass, field
from math import sqrt

from scipy.stats import binomtest


@dataclass(slots=True)
class MetricAccumulator:
    baseline_probability: float
    total: int = 0
    hits: int = 0
    current_miss_streak: int = 0
    max_miss_streak: int = 0
    rank_values: list[int] = field(default_factory=list)
    selected_mass_sum: float = 0.0

    def add(self, *, hit: bool, actual_rank: int, selected_mass: float) -> None:
        self.total += 1
        self.hits += int(hit)
        self.rank_values.append(actual_rank)
        self.selected_mass_sum += selected_mass
        if hit:
            self.current_miss_streak = 0
        else:
            self.current_miss_streak += 1
            self.max_miss_streak = max(self.max_miss_streak, self.current_miss_streak)

    def summary(self) -> dict[str, float | int | bool | None]:
        if not self.total:
            return {}
        hit_rate = self.hits / self.total
        low, high = wilson_interval(self.hits, self.total)
        ranks = sorted(self.rank_values)
        middle = len(ranks) // 2
        median_rank = (
            float(ranks[middle])
            if len(ranks) % 2
            else (ranks[middle - 1] + ranks[middle]) / 2.0
        )
        p_value = float(
            binomtest(
                self.hits,
                self.total,
                self.baseline_probability,
                alternative="greater",
            ).pvalue
        )
        return {
            "n": self.total,
            "hits": self.hits,
            "hit_rate": hit_rate,
            "baseline_probability": self.baseline_probability,
            "absolute_lift": hit_rate - self.baseline_probability,
            "relative_lift": (
                hit_rate / self.baseline_probability if self.baseline_probability else None
            ),
            "wilson_low": low,
            "wilson_high": high,
            "p_value_one_sided": p_value,
            "significant_at_0_05": p_value < 0.05,
            "max_miss_streak": self.max_miss_streak,
            "mean_actual_rank": sum(self.rank_values) / self.total,
            "median_actual_rank": median_rank,
            "mean_selected_probability_mass": self.selected_mass_sum / self.total,
        }


def wilson_interval(
    successes: int,
    total: int,
    z: float = 1.959963984540054,
) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denominator
    margin = z * sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)
