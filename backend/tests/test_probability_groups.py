from datetime import date, timedelta

import numpy as np

from app.core.enums import DEFAULT_K_VALUES, MARKET_SPACE_SIZE, MarketMask, ModelName
from app.quant.types import DrawVector
from app.services.probability_summary import (
    add_component_lists,
    ensemble_components,
    ensemble_history,
    rank_models,
    summarize_groups,
)


def test_probability_groups_have_all_seven_nested_sizes() -> None:
    grid = np.full((10, 10, 10, 10), 0.0001)
    groups = summarize_groups(grid)
    assert {group["mask"] for group in groups} == {mask.value for mask in MarketMask}
    for group in groups:
        ranking = group["ranking"]
        assert len(ranking) == 72
        assert len({row["candidate"] for row in ranking}) == 72
        assert [row["rank"] for row in ranking] == list(range(1, 73))
        assert [row["k"] for row in group["levels"]] == list(DEFAULT_K_VALUES)
        for level in group["levels"]:
            assert np.isclose(level["baseline"], level["k"] / MARKET_SPACE_SIZE[MarketMask(group["mask"])])
            assert np.isclose(level["model_mass"], level["baseline"])
    exact = next(group for group in groups if group["mask"] == "EXACT4")
    assert exact["ranking"][0]["candidate"] == "0000"
    assert exact["ranking"][-1]["candidate"] == "0071"


def test_model_rankings_use_only_eligible_draws_and_keep_ties() -> None:
    first = date(2025, 1, 1)
    draws = tuple(
        DrawVector(str(index), first + timedelta(days=index), (9, 9, 9, 9))
        for index in range(200)
    )
    assert rank_models(draws[:-1])["targets"] == 0
    result = rank_models(draws)
    assert result["targets"] == 100
    assert result["start"] == draws[100].draw_date.isoformat()
    assert result["end"] == draws[-1].draw_date.isoformat()
    assert set(result["rankings"]) == {mask.value for mask in MarketMask}
    for levels in result["rankings"].values():
        assert tuple(levels) == DEFAULT_K_VALUES
        for models in levels.values():
            assert {row["model"] for row in models} == {model.value for model in ModelName}
            assert [row["hits"] for row in models] == [100, 100, 100, 0]


def test_ensemble_compares_identical_codes_and_uses_only_eligible_windows() -> None:
    start = date(2025, 1, 1)
    draws = tuple(DrawVector(str(i), start + timedelta(days=i), (9, 9, 9, 9)) for i in range(105))
    components = ensemble_components(draws)
    groups = summarize_groups(np.mean(list(components.values()), axis=0))
    add_component_lists(groups, components)
    history = ensemble_history(draws)
    for group in groups:
        for source, codes in group["component_lists"].items():
            assert len(codes) == len(set(codes)) == 72
            assert all(source in group["scores"][code] for code in codes)
        for row in group["ranking"]:
            assert np.isclose(row["probability"], np.mean(list(group["scores"][row["candidate"]].values())))
        window, = history[group["mask"]][9]
        assert window["n"] == window["hits"]["ensemble"] == 5
        assert window["hits"]["uniform"] == 0
