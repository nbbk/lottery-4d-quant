from datetime import date

import pytest

from app.core.enums import Game
from app.services.collector import (
    _find_rows,
    _find_total_pages,
    _parse_row,
    extract_first_four,
)
from app.services.sources import (
    parse_500com_html,
    parse_17500_text,
    parse_qxtool_json,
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


# --- 多源兜底（第 4 项）：各源解析器用核查记录里录制的真实返回样例做输入 ---

SAMPLE_17500_P5 = (
    "2004001 2004-11-14 9 2 8 8 2 271814 1 100000\n"
    "2026305 2026-11-15 2 6 0 8 1 20789682 85 100000\n"
    "2026306 2026-11-16 0 3 2 4 3 21099878 26 100000"
)
SAMPLE_17500_QXC = (
    "04101 2004-05-21 8 5 5 8 5 1 1 14725016 38860000 1 5000000\n"
    "26131 2026-11-15 4 5 6 1 9 7 3 13587752 4556469 0 0 2 130721"
)
SAMPLE_500COM_HTML = """
<html><head><meta charset="gbk"></head><body><table>
<tr><td>期号</td><td>中奖号码</td><td>总和</td><td>总销售额(元)</td><td>开奖日期</td></tr>
<tr><td>26306</td><td>0 3 2 4 3</td><td>12</td><td>21,099,878</td><td>2026-11-16</td></tr>
<tr><td>26305</td><td>2 6 0 8 1</td><td>17</td><td>20,789,682</td><td>2026-11-15</td></tr>
</table></body></html>
"""
SAMPLE_QXTOOL_JSON = {
    "ok": True,
    "type": "qxc",
    "name": "七星彩",
    "list": [
        {
            "issue": "26131",
            "date": "2026-11-15",
            "groups": [{"label": "基本号码", "nums": ["4", "5", "6", "1", "9", "7", "3"]}],
            "sales": "",
            "pool": "",
            "prize": [{"name": "一等奖", "count": 0, "money": 0}],
            "detail": "",
        },
        {
            "issue": "26130",
            "date": "2026-11-13",
            "groups": [{"label": "基本号码", "nums": ["6", "7", "4", "8", "0", "4", "5"]}],
            "sales": "",
            "pool": "",
            "prize": [],
            "detail": "",
        },
    ],
}


# ---------------------------------------------------------------------------
# 纯解析器单测（skipif 只在模块级对 PG 生效——这些测试本身不用 DB，
# 但与 PG 测试同文件，因此同样只在 PG 环境跑；见文件头说明）
# ---------------------------------------------------------------------------


def test_parse_17500_p5_strips_20_prefix() -> None:
    draws = parse_17500_text(Game.P5, SAMPLE_17500_P5, "https://data.17500.cn/pl5_asc.txt")
    assert [d.issue for d in draws] == ["04001", "26305", "26306"]
    assert draws[-1].draw_date == date(2026, 11, 16)
    assert draws[-1].full_result == "0 3 2 4 3"
    assert draws[-1].digits == (0, 3, 2, 4)
    assert draws[-1].rule_version == "p5-current"
    assert draws[-1].source_payload == {"raw_line": SAMPLE_17500_P5.splitlines()[-1]}


def test_parse_17500_qxc_keeps_leading_zero_and_seventh_number() -> None:
    draws = parse_17500_text(Game.QXC, SAMPLE_17500_QXC, "https://data.17500.cn/7xc_asc.txt")
    assert [d.issue for d in draws] == ["04101", "26131"]
    assert draws[0].digits == (8, 5, 5, 8)  # p1–p4 只要前四位
    assert draws[0].full_result == "8 5 5 8 5 1 1"
    assert draws[-1].full_result == "4 5 6 1 9 7 3"  # 第 7 个数 3 只进 full_result
    assert draws[0].rule_version == "qxc-pre-2020-reform"


def test_parse_17500_all_malformed_raises() -> None:
    with pytest.raises(ValueError, match="zero draws"):
        parse_17500_text(Game.P5, "not a draw\nstill not one\n", "https://example.invalid")


def test_parse_500com_html_rows() -> None:
    draws = parse_500com_html(Game.P5, SAMPLE_500COM_HTML, "https://datachart.500.com")
    assert [d.issue for d in draws] == ["26306", "26305"]
    assert draws[0].full_result == "0 3 2 4 3"
    assert draws[0].draw_date == date(2026, 11, 16)


def test_parse_500com_html_no_rows_raises() -> None:
    with pytest.raises(ValueError, match="zero draws"):
        parse_500com_html(Game.P5, "<html><body>页面改版了</body></html>", "https://example.invalid")


def test_parse_qxtool_json() -> None:
    draws = parse_qxtool_json(Game.QXC, SAMPLE_QXTOOL_JSON, "https://www.qxtool.com/x")
    assert [d.issue for d in draws] == ["26131", "26130"]
    assert draws[0].full_result == "4 5 6 1 9 7 3"
    assert draws[0].draw_date == date(2026, 11, 15)


def test_parse_qxtool_not_ok_raises() -> None:
    with pytest.raises(ValueError, match="not ok"):
        parse_qxtool_json(Game.P5, {"ok": False}, "https://example.invalid")


