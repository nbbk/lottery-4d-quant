import pytest

from app.quant.metrics import MetricAccumulator, wilson_interval


def test_metric_summary_compares_against_random_baseline() -> None:
    metric = MetricAccumulator(baseline_probability=0.36)
    for index in range(100):
        metric.add(hit=index < 45, actual_rank=index + 1, selected_mass=0.40)
    summary = metric.summary()
    assert summary["n"] == 100
    assert summary["hits"] == 45
    assert summary["hit_rate"] == pytest.approx(0.45)
    assert summary["absolute_lift"] == pytest.approx(0.09)
    assert summary["relative_lift"] == pytest.approx(1.25)
    assert 0 <= summary["wilson_low"] <= summary["wilson_high"] <= 1


def test_wilson_empty_sample() -> None:
    assert wilson_interval(0, 0) == (0.0, 0.0)
