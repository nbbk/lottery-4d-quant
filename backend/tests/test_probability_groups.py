import numpy as np

from app.core.enums import DEFAULT_K_VALUES, MARKET_SPACE_SIZE, MarketMask
from app.services.probability_summary import summarize_groups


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
