"""第三方开奖数据源适配器（多源兜底采集，第 4 项）。

背景：官方接口 webapi.sporttery.cn 被 WAF 拦（HTTP 567），采集器
原来只会调官方源，官方一挂整个采集就停。改为“官方优先、失败后按
COLLECTOR_SOURCES 顺序轮询第三方源”，一个不行换下一个。

设计（见核查记录 §4.4）：
- 注册表模式：新源 = 1 个解析函数 + 1 个适配器类 + 注册表 1 行，
  主流程（取页循环、落库、run-now、worker）一个字都不动。
- 每个适配器只做两件事：``fetch_page``（按现有“页”语义取数，
  页内一律按开奖日倒序、最新在前，与官方源一致）和 ``fetch_issues``
  （按期号单查，供交叉核对用；没有单查能力的源返回空 dict）。
- 独立性分组（``group``）：qxtool 是官方接口的中转，与官方算同一
  上游（group="official"），它与官方一致不算两源核对；其余源各算
  独立组。
- 健康状态落库（``source_health`` 表）：Worker 与 API 是两个进程，
  只放内存的话 API 进程的健康接口永远是空的。

已实测的源现状（2026-11-17 12:08，本 VM）：
- 17500：不带 UA 的 curl 会 429，带浏览器 UA 立即 200，全量文件
  完整（P5 7780 行、QXC 3414 行）。因此本模块所有请求都带浏览器 UA。
- 500.com：中午还通，12:08 起返回 567（TencentEdgeOne），属于
  间歇性拦截——适配器必须把 567 当失败、自动切下一源。
- qxtool：一直通，JSON，最新在前。

未验证的部分（owlcloud / juhe / liuliu1 均无 Key）：
- 它们的解析函数按文档/惯例写了最宽容的字段查找，但**没有真实
  返回样例验证过**，代码里凡是猜测的字段都标了 UNVERIFIED。
  启用前必须拿 Key 实测（见 docs/DATA_SOURCES.md）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.preferences import runtime_settings as settings
from app.core.enums import Game
from app.models import SourceHealth

logger = logging.getLogger(__name__)

_QXC_CURRENT_RULE_FIRST_DRAW = date(2020, 10, 13)

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
"""所有第三方请求都带浏览器 UA：17500 对 curl 默认 UA 会 429，带 UA 即通。"""

_QXTOOL_MAX_SIZE = 50


@dataclass(frozen=True, slots=True)
class ParsedDraw:
    game: Game
    issue: str
    draw_date: date
    full_result: str
    digits: tuple[int, int, int, int]
    rule_version: str
    source_url: str
    source_hash: str
    source_payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class FetchedPage:
    game: Game
    source_url: str
    page_no: int
    response_hash: str
    total_pages: int | None
    draws: tuple[ParsedDraw, ...]


def utcnow() -> datetime:
    return datetime.now(UTC)


def parse_draw_date(raw: str) -> date:
    value = raw.strip().replace("/", "-")
    value = value.split("T", 1)[0].split(" ", 1)[0]
    for pattern in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported draw date: {raw!r}")


def rule_version_for(game: Game, draw_date: date) -> str:
    if game == Game.P5:
        return "p5-current"
    return (
        "qxc-current"
        if draw_date >= _QXC_CURRENT_RULE_FIRST_DRAW
        else "qxc-pre-2020-reform"
    )


def extract_first_four(raw_result: str) -> tuple[int, int, int, int]:
    result = raw_result.strip()
    tokens = re.findall(r"\d+", result)
    if len(tokens) >= 4 and all(len(token) == 1 for token in tokens[:4]):
        digits = tuple(int(token) for token in tokens[:4])
        return digits  # type: ignore[return-value]
    compact = "".join(character for character in result if character.isdigit())
    if len(compact) < 4:
        raise ValueError(f"Draw result has fewer than four digits: {raw_result!r}")
    digits = tuple(int(character) for character in compact[:4])
    return digits  # type: ignore[return-value]


def result_digits(full_result: str) -> tuple[int, ...]:
    """号码字符串归一化为数字元组（供跨源比对；七星彩第 7 个数 0–14 保留原值）。"""
    return tuple(int(token) for token in re.findall(r"\d+", full_result))


def normalize_p5_issue(raw: str) -> str:
    """17500 文件里排列五期号是 7 位（2026306），去 `20` 前缀变 5 位（26306），
    与官方 lotteryDrawNum 格式对齐；早期的 2004001 → 04001（前导零保留）。"""
    raw = raw.strip()
    if len(raw) == 7 and raw.startswith("20"):
        return raw[2:]
    return raw


def _numbers_from_tokens(tokens: list[str], count: int) -> list[int] | None:
    if len(tokens) < count:
        return None
    numbers: list[int] = []
    for token in tokens[:count]:
        if not token.isdigit() or len(token) > 2:
            return None
        numbers.append(int(token))
    return numbers


def _make_draw(
    game: Game,
    issue: str,
    draw_date: date,
    numbers: list[int],
    source_url: str,
    source_payload: dict[str, Any],
) -> ParsedDraw:
    expected = 5 if game == Game.P5 else 7
    if len(numbers) < expected:
        raise ValueError(f"too few numbers for {game.value}: {numbers!r}")
    numbers = numbers[:expected]
    full_result = " ".join(str(number) for number in numbers)
    source_hash = hashlib.sha256(
        json.dumps(source_payload, ensure_ascii=False, sort_keys=True, default=str).encode(
            "utf-8"
        )
    ).hexdigest()
    return ParsedDraw(
        game=game,
        issue=issue,
        draw_date=draw_date,
        full_result=full_result,
        digits=extract_first_four(full_result),
        rule_version=rule_version_for(game, draw_date),
        source_url=source_url,
        source_hash=source_hash,
        source_payload=source_payload,
    )


# ---------------------------------------------------------------------------
# 解析器（纯函数，可单测；输入为各源的真实返回样例）
# ---------------------------------------------------------------------------


def parse_17500_text(
    game: Game, text: str, source_url: str
) -> tuple[ParsedDraw, ...]:
    """17500 纯文本全量文件：一行一期，空格分隔。

    P5：`2026306 2026-11-16 0 3 2 4 3 21099878 26 100000`
    QXC：`26131 2026-11-15 4 5 6 1 9 7 3 13587752 ...`
    第 1 列期号、第 2 列日期、第 3 列起是号码（P5 5 个、QXC 7 个），
    后面是销售额等奖级字段（本项目不用）。行尾可能没有换行。
    坏行跳过并计数；整文件一行都解析不出时抛错（触发兜底切换）。
    """
    expected = 5 if game == Game.P5 else 7
    draws: list[ParsedDraw] = []
    skipped = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        tokens = line.split()
        if len(tokens) < 2 + expected:
            skipped += 1
            continue
        issue_raw, date_raw = tokens[0], tokens[1]
        numbers = _numbers_from_tokens(tokens[2:], expected)
        if not issue_raw.isdigit() or numbers is None:
            skipped += 1
            continue
        try:
            draw_date = parse_draw_date(date_raw)
        except ValueError:
            skipped += 1
            continue
        issue = normalize_p5_issue(issue_raw) if game == Game.P5 else issue_raw
        draws.append(
            _make_draw(
                game,
                issue,
                draw_date,
                numbers,
                source_url,
                {"raw_line": line},
            )
        )
    if skipped:
        logger.warning("17500 %s: skipped %d malformed lines", game.value, skipped)
    if not draws:
        raise ValueError(f"17500 file for {game.value} parsed to zero draws")
    return tuple(draws)


def parse_500com_html(
    game: Game, html: str, source_url: str
) -> tuple[ParsedDraw, ...]:
    """500.com datachart HTML 表格片段（GBK 编码，调用方负责先解码）。

    行格式：`26306 0 3 2 4 3 12 21,099,878 2026-11-16`
    （期号 / 号码 / 总和 / 总销售额 / 开奖日期）。
    按 <tr> 切行再去标签，正则抽期号+号码+日期——中间多一两列
    也不怕；整页一行都抽不出时抛错（页面改版 → 触发兜底切换）。
    """
    expected = 5 if game == Game.P5 else 7
    numbers_pattern = rf"(?:\d{{1,2}}\s+){{{expected - 1}}}\d{{1,2}}"
    row_pattern = re.compile(
        r"(\d{5})\s+(" + numbers_pattern + r")\b.*?(\d{4}-\d{2}-\d{2})"
    )
    draws: list[ParsedDraw] = []
    for chunk in re.split(r"<tr[^>]*>", html, flags=re.IGNORECASE):
        text = re.sub(r"<[^>]+>", " ", chunk)
        match = row_pattern.search(text)
        if not match:
            continue
        issue_raw, numbers_raw, date_raw = match.groups()
        numbers = [int(token) for token in re.findall(r"\d+", numbers_raw)]
        if len(numbers) != expected:
            continue
        try:
            draw_date = parse_draw_date(date_raw)
        except ValueError:
            continue
        draws.append(
            _make_draw(
                game,
                issue_raw,
                draw_date,
                numbers,
                source_url,
                {"raw_row": re.sub(r"\s+", " ", text).strip()},
            )
        )
    if not draws:
        raise ValueError(f"500.com table for {game.value} parsed to zero draws")
    return tuple(draws)


def parse_qxtool_json(
    game: Game, payload: Any, source_url: str
) -> tuple[ParsedDraw, ...]:
    """qxtool lottery-api.php 的 JSON：`{"ok": true, "list": [...]}`，
    每期 `{"issue", "date", "groups": [{"nums": [...]}]}`，最新在前。
    sales/pool 为空、prize 全 0 是已知情况，本项目只要号码+日期。
    """
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ValueError(f"qxtool response not ok: {str(payload)[:200]!r}")
    items = payload.get("list")
    if not isinstance(items, list):
        raise ValueError("qxtool response has no list")
    expected = 5 if game == Game.P5 else 7
    draws: list[ParsedDraw] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        issue = str(item.get("issue", "")).strip()
        date_raw = str(item.get("date", "")).strip()
        numbers: list[int] = []
        for group in item.get("groups") or []:
            if isinstance(group, dict) and group.get("nums"):
                raw_nums = group["nums"]
                if isinstance(raw_nums, list) and all(
                    str(x).strip().isdigit() for x in raw_nums
                ):
                    numbers = [int(x) for x in raw_nums]
                break
        if not issue or len(numbers) < expected or not date_raw:
            continue
        try:
            draw_date = parse_draw_date(date_raw)
        except ValueError:
            continue
        draws.append(
            _make_draw(game, issue, draw_date, numbers, source_url, item)
        )
    if not draws:
        raise ValueError(f"qxtool list for {game.value} parsed to zero draws")
    return tuple(draws)


def _flexible_fields(item: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = item.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _numbers_from_value(value: Any, expected: int) -> list[int] | None:
    if isinstance(value, list):
        tokens = [str(x).strip() for x in value]
    elif isinstance(value, str):
        tokens = re.findall(r"\d+", value)
    else:
        return None
    numbers = _numbers_from_tokens(tokens, expected)
    return numbers


def parse_owlcloud_json(
    game: Game, payload: Any, source_url: str
) -> tuple[tuple[ParsedDraw, ...], int | None]:
    """开奖档案馆 /draws 的 JSON（UNVERIFIED：无 Key，没见过真实返回）。

    按其 OpenAPI 的字段惯例做最宽容的查找：列表可能在 data/list/
    results/draws 下；total 可能在顶层 total 或 pagination.total。
    字段名猜测（issue/draw_date/numbers 等）若与真实返回对不上，
    解析会返回零条并抛错——这是有意为之：宁可切下一源，也不要
    把猜错的数据入库。启用前必须拿 Key 实测（见 docs/DATA_SOURCES.md）。
    """
    items: Any = None
    total: int | None = None
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("data", "list", "results", "draws"):
            value = payload.get(key)
            if isinstance(value, list):
                items = value
                break
        raw_total = payload.get("total")
        if isinstance(raw_total, int):
            total = raw_total
        elif isinstance(payload.get("pagination"), dict):
            raw_total = payload["pagination"].get("total")
            if isinstance(raw_total, int):
                total = raw_total
    if not isinstance(items, list):
        raise ValueError(f"owlcloud response has no draw list: {str(payload)[:200]!r}")
    expected = 5 if game == Game.P5 else 7
    draws: list[ParsedDraw] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        issue = _flexible_fields(
            item, ("issue", "issue_no", "expect", "term", "lottery_no")
        )
        date_raw = _flexible_fields(
            item, ("draw_date", "date", "open_date", "draw_time", "opendate")
        )
        numbers = _numbers_from_value(
            item.get("numbers", item.get("number", item.get("result", item.get("open_code")))),
            expected,
        )
        if not issue or numbers is None or not date_raw:
            continue
        try:
            draw_date = parse_draw_date(date_raw)
        except ValueError:
            continue
        draws.append(_make_draw(game, issue, draw_date, numbers, source_url, item))
    if not draws:
        raise ValueError(f"owlcloud list for {game.value} parsed to zero draws")
    return tuple(draws), total


def parse_juhe_json(
    game: Game, payload: Any, source_url: str
) -> ParsedDraw:
    """聚合数据 lottery/query 的 JSON（UNVERIFIED：无 Key，没见过真实返回）。

    文档只确认了 lottery_id 字段名；返回体按聚合数据同类接口的惯例
    猜测（result.lottery_no / lottery_date / lottery_numbers），
    字段名若对不上会抛错并切下一源。lottery_id 的 P5/QXC 取值同样
    未验证（见 settings.source_juhe_*_id），启用前必须拿 Key 实测。
    """
    if not isinstance(payload, dict):
        raise ValueError(f"juhe response is not an object: {str(payload)[:200]!r}")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise ValueError(f"juhe response has no result: {str(payload)[:200]!r}")
    expected = 5 if game == Game.P5 else 7
    issue = _flexible_fields(result, ("lottery_no", "no", "expect", "issue"))
    date_raw = _flexible_fields(
        result, ("lottery_date", "date", "open_date", "draw_date", "opendate")
    )
    numbers = _numbers_from_value(
        result.get(
            "lottery_numbers",
            result.get("numbers", result.get("open_code", result.get("result"))),
        ),
        expected,
    )
    if not issue or numbers is None or not date_raw:
        raise ValueError(f"juhe result missing issue/date/numbers: {str(result)[:200]!r}")
    return _make_draw(game, issue, parse_draw_date(date_raw), numbers, source_url, result)


def parse_liuliu1_json(
    game: Game, payload: Any, source_url: str
) -> ParsedDraw:
    """幻影 API lottery 的 JSON（UNVERIFIED：无 Key，没见过真实返回）。

    文档示例：`{success, data: {caipiaoid, issueno, number（空格分隔）,
    opendate, ...}}`。caipiaoid 映射两份文档打架（最新接口说
    15=七星彩/17=排列五，历史接口说 15=排列五/16=七星彩），这里按
    “最新”接口取值（settings.source_liuliu1_*_id），启用前必须
    拿 Key 实测确认，否则会采错彩种。
    """
    if not isinstance(payload, dict):
        raise ValueError(f"liuliu1 response is not an object: {str(payload)[:200]!r}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError(f"liuliu1 response has no data: {str(payload)[:200]!r}")
    expected = 5 if game == Game.P5 else 7
    issue = _flexible_fields(data, ("issueno", "issue", "expect"))
    date_raw = _flexible_fields(data, ("opendate", "date", "draw_date", "open_date"))
    numbers = _numbers_from_value(data.get("number", data.get("numbers")), expected)
    if not issue or numbers is None or not date_raw:
        raise ValueError(f"liuliu1 data missing issue/date/numbers: {str(data)[:200]!r}")
    return _make_draw(game, issue, parse_draw_date(date_raw), numbers, source_url, data)


# ---------------------------------------------------------------------------
# HTTP 取数（带退避重试；429/5xx/网络错误才重试，解析错误不重试）
# ---------------------------------------------------------------------------


def _get_with_retries(
    http: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    attempts: int = 2,
) -> httpx.Response:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = http.get(url, params=params, headers=headers)
            if response.status_code == 429 or response.status_code >= 500:
                retry_after = response.headers.get("Retry-After")
                delay = 2.0 * (2**attempt)
                if retry_after and retry_after.replace(".", "", 1).isdigit():
                    delay = float(retry_after)
                last_error = RuntimeError(
                    f"HTTP {response.status_code} from {url}"
                )
                if attempt + 1 < attempts:
                    time.sleep(min(delay, 30.0) + random.random() * 0.5)
                    continue
                raise last_error
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2.0 * (2**attempt) + random.random() * 0.5)
    raise RuntimeError(f"GET {url} failed after {attempts} attempts: {last_error}")


def _default_headers() -> dict[str, str]:
    return {"User-Agent": BROWSER_UA, "Accept": "*/*"}


def _page(
    game: Game,
    source_url: str,
    page_no: int,
    response_hash: str,
    total_pages: int | None,
    draws: tuple[ParsedDraw, ...],
) -> FetchedPage:
    return FetchedPage(
        game=game,
        source_url=source_url,
        page_no=page_no,
        response_hash=response_hash,
        total_pages=total_pages,
        draws=draws,
    )


def _desc(draws: tuple[ParsedDraw, ...]) -> tuple[ParsedDraw, ...]:
    """页内按开奖日倒序、最新在前（与官方源第 1 页的顺序一致）。"""
    return tuple(sorted(draws, key=lambda d: (d.draw_date, d.issue), reverse=True))


# ---------------------------------------------------------------------------
# 适配器（注册表模式：新源 = 1 个类 + 注册表 1 行 + 顺序里加名字）
# ---------------------------------------------------------------------------


class BaseSourceAdapter(ABC):
    """单个数据源的取数 + 解析。

    ``fetch_page`` 按现有“页”语义取数（page_size 沿用
    settings.collector_page_size）；``fetch_issues`` 按期号单查，
    供交叉核对用——没有单查能力的源返回空 dict，链会试下一个源。
    """

    name: str = ""
    group: str = ""
    needs_key: bool = False
    history_mode: str = "recent"  # "full" | "recent" | "single"
    bulk_lookup: bool = False  # fetch_issues 可从已取数据里直接查（零额外请求）
    single_lookup: bool = False  # fetch_issues 每期要发一次请求

    def has_key(self) -> bool:
        """是否配了该源需要的 Key。基类（免 Key 的源）恒为 False；
        需要 Key 的源由子类重写，按 .env 里的 Key 判定。"""
        return False

    @abstractmethod
    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage: ...

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        return {}

    def matches_url(self, url: str) -> bool:
        return False

    def close(self) -> None:
        return None


class TextFileSource(BaseSourceAdapter):
    """17500.cn 纯文本全量文件（主兜底）。

    一次下载即全量历史（P5 7780 行、QXC 3414 行），页内按最新倒序
    切片；文件在一次 job 内只拉一次（实例级缓存），后续页全是内存
    切片，不重复发请求。开奖后约 2–3 小时文件才更新，每日同步一次
    足够，不要高频刷（本站会 429）。
    """

    name = "17500"
    group = "17500"
    history_mode = "full"
    bulk_lookup = True

    def __init__(self) -> None:
        self._cache: dict[str, tuple[ParsedDraw, ...]] = {}
        self._cache_hash: dict[str, str] = {}

    def _url(self, game: Game) -> str:
        return (
            settings.source_17500_pl5_url
            if game == Game.P5
            else settings.source_17500_qxc_url
        )

    def _ensure(self, game: Game, http: httpx.Client) -> tuple[ParsedDraw, ...]:
        if game.value not in self._cache:
            url = self._url(game)
            response = _get_with_retries(http, url, headers=_default_headers())
            draws = parse_17500_text(game, response.text, url)
            self._cache[game.value] = _desc(draws)
            self._cache_hash[game.value] = hashlib.sha256(
                response.content
            ).hexdigest()
        return self._cache[game.value]

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        draws = self._ensure(game, http)
        page_size = settings.collector_page_size
        total_pages = max(1, -(-len(draws) // page_size))
        start = (page_no - 1) * page_size
        page_draws = tuple(draws[start : start + page_size])
        return _page(
            game,
            self._url(game),
            page_no,
            self._cache_hash[game.value],
            total_pages,
            page_draws,
        )

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        draws = self._ensure(game, http)
        return {d.issue: d for d in draws if d.issue in issues}

    def matches_url(self, url: str) -> bool:
        return "17500.cn" in url


class HtmlTableSource(BaseSourceAdapter):
    """500.com datachart HTML 表格（交叉核对 + 备用）。

    返回最近约 100 期（start/end 参数实测不 filter），因此只作
    近期数据 + 交叉核对，全量回填不靠它。返回 GBK 编码，必须按
    GBK 解码。注意：本站 2026-11-17 下午起对本 VM 出口 IP 间歇
    返回 567——失败即切下一源，不要重试死磕。
    """

    name = "500com"
    group = "500com"
    history_mode = "recent"
    bulk_lookup = True

    def __init__(self) -> None:
        self._cache: dict[str, tuple[ParsedDraw, ...]] = {}
        self._cache_hash: dict[str, str] = {}

    def _url(self, game: Game) -> str:
        path = "plw" if game == Game.P5 else "qxc"
        return f"{settings.source_500com_base_url}/{path}/history/inc/history.php"

    def _ensure(self, game: Game, http: httpx.Client) -> tuple[ParsedDraw, ...]:
        if game.value not in self._cache:
            url = self._url(game)
            response = _get_with_retries(http, url, headers=_default_headers())
            html = response.content.decode("gbk", errors="replace")
            draws = parse_500com_html(game, html, url)
            self._cache[game.value] = _desc(draws)
            self._cache_hash[game.value] = hashlib.sha256(
                response.content
            ).hexdigest()
        return self._cache[game.value]

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        draws = self._ensure(game, http)
        if page_no > 1:
            return _page(
                game, self._url(game), page_no, self._cache_hash[game.value], 1, ()
            )
        return _page(
            game,
            self._url(game),
            page_no,
            self._cache_hash[game.value],
            1,
            tuple(draws[: settings.collector_page_size]),
        )

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        draws = self._ensure(game, http)
        return {d.issue: d for d in draws if d.issue in issues}

    def matches_url(self, url: str) -> bool:
        return "500.com" in url


class QxtoolSource(BaseSourceAdapter):
    """qxtool lottery-api.php（轻量实时源）。

    JSON 最干净；默认最新 10 期，size=50 可拿 50 期，issue= 可单期查。
    它是官方接口的中转（group="official"，与官方算同一上游），
    因此它与官方一致不算两源核对。服务端 60 秒缓存，调用不要
    快于每分钟 1 次——本模块每 job 只拉一次最新 50 期。
    """

    name = "qxtool"
    group = "official"
    history_mode = "recent"
    single_lookup = True

    def __init__(self) -> None:
        self._cache: dict[str, tuple[ParsedDraw, ...]] = {}

    def _params(self, game: Game) -> dict[str, str]:
        return {"type": "pl5" if game == Game.P5 else "qxc"}

    def _ensure_latest(self, game: Game, http: httpx.Client) -> tuple[ParsedDraw, ...]:
        if game.value not in self._cache:
            url = settings.source_qxtool_url
            params = {**self._params(game), "size": str(_QXTOOL_MAX_SIZE)}
            response = _get_with_retries(http, url, params=params, headers=_default_headers())
            draws = parse_qxtool_json(game, response.json(), str(response.url))
            self._cache[game.value] = _desc(draws)
        return self._cache[game.value]

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        draws = self._ensure_latest(game, http)
        if page_no > 1:
            return _page(
                game,
                settings.source_qxtool_url,
                page_no,
                hashlib.sha256(b"qxtool-cache").hexdigest(),
                1,
                (),
            )
        return _page(
            game,
            settings.source_qxtool_url,
            page_no,
            hashlib.sha256(
                json.dumps(
                    [d.issue for d in draws], ensure_ascii=False
                ).encode()
            ).hexdigest(),
            1,
            tuple(draws[: settings.collector_page_size]),
        )

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        found = {d.issue: d for d in self._ensure_latest(game, http) if d.issue in issues}
        missing = issues - set(found)
        for issue in sorted(missing):
            try:
                params = {**self._params(game), "issue": issue}
                response = _get_with_retries(
                    http,
                    settings.source_qxtool_url,
                    params=params,
                    headers=_default_headers(),
                )
                draws = parse_qxtool_json(game, response.json(), str(response.url))
                for draw in draws:
                    if draw.issue == issue:
                        found[issue] = draw
            except Exception as exc:  # noqa: BLE001
                logger.warning("qxtool single-issue lookup failed issue=%s: %s", issue, exc)
        return found

    def matches_url(self, url: str) -> bool:
        return "qxtool.com" in url


class OwlcloudSource(BaseSourceAdapter):
    """开奖档案馆 caipiao.owlcloud.cn（UNVERIFIED：无 Key，未实测）。

    API 最干净（/draws 分页、/draws/export 全量、单期查询），但站点
    只有 13 天历史、个人项目，绝不能当主力，只能当“注册验证后启用”
    的补充源。彩种 slug（默认 pl5/qxc）与返回字段名均未验证；
    解析返回零条时会抛错、链自动切下一源，宁可不用也不入库猜错的数据。
    """

    name = "owlcloud"
    group = "owlcloud"
    needs_key = True
    history_mode = "full"
    single_lookup = True

    def has_key(self) -> bool:
        return bool(settings.owlcloud_api_key.strip())

    def _slug(self, game: Game) -> str:
        return (
            settings.source_owlcloud_pl5_slug
            if game == Game.P5
            else settings.source_owlcloud_qxc_slug
        )

    def _headers(self) -> dict[str, str]:
        return {
            **_default_headers(),
            "Authorization": f"Bearer {settings.owlcloud_api_key.strip()}",
        }

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        url = f"{settings.source_owlcloud_base_url}/api/v1/draws"
        params: dict[str, Any] = {
            "lottery": self._slug(game),
            "page": page_no,
            "page_size": settings.collector_page_size,
        }
        response = _get_with_retries(http, url, params=params, headers=self._headers())
        draws, total = parse_owlcloud_json(game, response.json(), str(response.url))
        total_pages = None
        if total is not None:
            total_pages = max(1, -(-total // settings.collector_page_size))
        return _page(
            game,
            str(response.url),
            page_no,
            hashlib.sha256(response.content).hexdigest(),
            total_pages,
            _desc(draws),
        )

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        found: dict[str, ParsedDraw] = {}
        slug = self._slug(game)
        for issue in sorted(issues):
            try:
                url = (
                    f"{settings.source_owlcloud_base_url}/api/v1/draws/{slug}/{issue}"
                )
                response = _get_with_retries(http, url, headers=self._headers())
                draws, _ = parse_owlcloud_json(game, response.json(), str(response.url))
                for draw in draws:
                    if draw.issue == issue:
                        found[issue] = draw
            except Exception as exc:  # noqa: BLE001
                logger.warning("owlcloud single-issue lookup failed issue=%s: %s", issue, exc)
        return found

    def matches_url(self, url: str) -> bool:
        return "owlcloud" in url


class JuheSource(BaseSourceAdapter):
    """聚合数据 lottery/query（UNVERIFIED：无 Key，未实测）。

    一次只查一期（最新或指定期号），没有批量历史接口——全量回填
    要一期调一次，不适合回填，只适合近期增量与单期核对。
    lottery_id 的 P5/QXC 取值未验证（settings.source_juhe_*_id），
    返回字段名按同类接口惯例猜测，启用前必须拿 Key 实测。
    """

    name = "juhe"
    group = "juhe"
    needs_key = True
    history_mode = "single"
    single_lookup = True

    def has_key(self) -> bool:
        return bool(settings.juhe_api_key.strip())

    def _lottery_id(self, game: Game) -> str:
        return (
            settings.source_juhe_pl5_id if game == Game.P5 else settings.source_juhe_qxc_id
        )

    def _query(self, game: Game, http: httpx.Client, issue: str | None = None) -> ParsedDraw:
        params: dict[str, Any] = {
            "key": settings.juhe_api_key.strip(),
            "lottery_id": self._lottery_id(game),
        }
        if issue is not None:
            params["lottery_no"] = issue
        response = _get_with_retries(
            http, settings.source_juhe_url, params=params, headers=_default_headers()
        )
        return parse_juhe_json(game, response.json(), str(response.url))

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        if page_no > 1:
            return _page(game, settings.source_juhe_url, page_no, "", 1, ())
        draw = self._query(game, http)
        return _page(
            game, settings.source_juhe_url, page_no, draw.source_hash, 1, (draw,)
        )

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        found: dict[str, ParsedDraw] = {}
        for issue in sorted(issues):
            try:
                draw = self._query(game, http, issue=issue)
                if draw.issue == issue:
                    found[issue] = draw
            except Exception as exc:  # noqa: BLE001
                logger.warning("juhe single-issue lookup failed issue=%s: %s", issue, exc)
        return found

    def matches_url(self, url: str) -> bool:
        return "juhe.cn" in url


class Liuliu1Source(BaseSourceAdapter):
    """幻影 API lottery（最后备选，UNVERIFIED：无 Key，未实测）。

    两份文档的 caipiaoid 映射打架（最新接口说 15=七星彩/17=排列五，
    历史接口说 15=排列五/16=七星彩），这里按“最新”接口取值；
    启用前必须先实测确认，否则会采错彩种。按次积分计费，
    前面几个源都正常时不用开这个。
    """

    name = "liuliu1"
    group = "liuliu1"
    needs_key = True
    history_mode = "single"
    single_lookup = True

    def has_key(self) -> bool:
        return bool(settings.liuliu1_api_key.strip())

    def _caipiaoid(self, game: Game) -> str:
        return (
            settings.source_liuliu1_pl5_id
            if game == Game.P5
            else settings.source_liuliu1_qxc_id
        )

    def _query(self, game: Game, http: httpx.Client, issue: str | None = None) -> ParsedDraw:
        params: dict[str, Any] = {
            "api": "lottery",
            "caipiaoid": self._caipiaoid(game),
            "key": settings.liuliu1_api_key.strip(),
        }
        if issue is not None:
            params["issueno"] = issue
        response = _get_with_retries(
            http, settings.source_liuliu1_url, params=params, headers=_default_headers()
        )
        return parse_liuliu1_json(game, response.json(), str(response.url))

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        if page_no > 1:
            return _page(game, settings.source_liuliu1_url, page_no, "", 1, ())
        draw = self._query(game, http)
        return _page(
            game, settings.source_liuliu1_url, page_no, draw.source_hash, 1, (draw,)
        )

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        found: dict[str, ParsedDraw] = {}
        for issue in sorted(issues):
            try:
                draw = self._query(game, http, issue=issue)
                if draw.issue == issue:
                    found[issue] = draw
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "liuliu1 single-issue lookup failed issue=%s: %s", issue, exc
                )
        return found

    def matches_url(self, url: str) -> bool:
        return "liuliu1.com" in url


#: 第三方适配器注册表：新源 = 1 个类 + 这里 1 行 + 顺序里加名字。
THIRD_PARTY_ADAPTER_CLASSES: dict[str, type[BaseSourceAdapter]] = {
    "17500": TextFileSource,
    "500com": HtmlTableSource,
    "qxtool": QxtoolSource,
    "owlcloud": OwlcloudSource,
    "juhe": JuheSource,
    "liuliu1": Liuliu1Source,
}


# ---------------------------------------------------------------------------
# 健康状态（落库，Worker 与 API 两进程共见）
# ---------------------------------------------------------------------------


def load_source_health(session: Session) -> dict[str, SourceHealth]:
    return {row.source: row for row in session.scalars(select(SourceHealth))}


def source_in_cooldown(row: SourceHealth | None, now: datetime) -> bool:
    return (
        row is not None
        and row.cooldown_until is not None
        and (
            row.cooldown_until
            if row.cooldown_until.tzinfo is not None
            else row.cooldown_until.replace(tzinfo=UTC)
        ) > now
    )


def record_source_attempt(
    session: Session,
    name: str,
    *,
    ok: bool,
    latency_ms: int,
    error: str | None = None,
) -> None:
    """记一次取数尝试的结果（成功清零失败计数；失败累计，满阈值进冷却）。

    立即提交——健康是遥测数据，不能跟着采集任务的事务一起回滚丢掉。
    永远不抛错：记健康失败不能反过来搞垮采集任务。
    """
    try:
        now = utcnow()
        row = session.get(SourceHealth, name)
        if row is None:
            row = SourceHealth(source=name, consecutive_failures=0)
            session.add(row)
        if ok:
            row.consecutive_failures = 0
            row.cooldown_until = None
            row.last_success_at = now
        else:
            row.consecutive_failures = (row.consecutive_failures or 0) + 1
            row.last_failure_at = now
            row.last_error = (error or "")[:1000]
            if row.consecutive_failures >= settings.collector_source_max_failures:
                row.cooldown_until = now + timedelta(
                    hours=settings.collector_source_cooldown_hours
                )
                logger.warning(
                    "source=%s cooling down after %d consecutive failures until %s",
                    name,
                    row.consecutive_failures,
                    row.cooldown_until,
                )
        row.last_latency_ms = latency_ms
        session.commit()
    except Exception:  # noqa: BLE001
        session.rollback()
        logger.warning(
            "failed to record health for source %s", name, exc_info=True
        )
