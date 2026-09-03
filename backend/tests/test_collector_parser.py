from datetime import date

import pytest

from app.core.enums import Game
from app.services.collector import (
    _find_rows,
    _find_total_pages,
    _parse_row,
    extract_first_four,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0 1 2 3 4", (0, 1, 2, 3)),
        ("01234", (0, 1, 2, 3)),
        ("4 1 7 4 2 6 + 12", (4, 1, 7, 4)),
        ("4,1,7,4,2,6,12", (4, 1, 7, 4)),
    ],
)
def test_extract_first_four_preserves_leading_zero(raw: str, expected: tuple[int, ...]) -> None:
    assert extract_first_four(raw) == expected


def test_nested_official_payload_helpers() -> None:
    payload = {"value": {"list": [{"lotteryDrawNum": "26001"}], "pages": 42}}
    assert _find_rows(payload) == [{"lotteryDrawNum": "26001"}]
    assert _find_total_pages(payload) == 42


def test_parse_official_row() -> None:
    row = {
        "lotteryDrawNum": "26001",
        "lotteryDrawResult": "0 1 2 3 4",
        "lotteryDrawTime": "2026-01-01 20:30:00",
    }
    parsed = _parse_row(Game.P5, row, "https://example.invalid")
    assert parsed.issue == "26001"
    assert parsed.draw_date == date(2026, 1, 1)
    assert parsed.digits == (0, 1, 2, 3)
    assert parsed.source_hash


def test_qxc_rule_period_is_derived_from_draw_date() -> None:
    legacy = _parse_row(
        Game.QXC,
        {
            "lotteryDrawNum": "20099",
            "lotteryDrawResult": "0 1 2 3 4 5 6",
            "lotteryDrawTime": "2020-10-09",
        },
        "https://example.invalid",
    )
    current = _parse_row(
        Game.QXC,
        {
            "lotteryDrawNum": "20100",
            "lotteryDrawResult": "0 1 2 3 4 5 + 14",
            "lotteryDrawTime": "2020-10-13",
        },
        "https://example.invalid",
    )
    assert legacy.rule_version == "qxc-pre-2020-reform"
    assert current.rule_version == "qxc-current"
