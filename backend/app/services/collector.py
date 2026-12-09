from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import random
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.services.preferences import configured_for, effective_settings, runtime_settings as settings
from app.core.enums import CollectorMode, Game, RunStatus
from app.models import CollectorRun, Draw, SourceSnapshot
from app.services.sources import (
    THIRD_PARTY_ADAPTER_CLASSES,
    BaseSourceAdapter,
    FetchedPage,
    ParsedDraw,
    extract_first_four,
    load_source_health,
    parse_draw_date,
    record_source_attempt,
    result_digits,
    rule_version_for,
    source_in_cooldown,
)
from app.services.stale_jobs import execution_lock, reclaim_stale_job_if_needed

logger = logging.getLogger(__name__)

# 以下名字原来定义在本文件，现已移到 services/sources.py（第三方适配器
# 与官方解析共用）；这里保留别名，现有引用与测试不用改。
_parse_date = parse_draw_date
_rule_version = rule_version_for
_REQUEST_HEADER_PROFILES: tuple[dict[str, str], ...] = (
    {
        "Referer": "https://www.lottery.gov.cn/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/152.0.0.0 Safari/537.36"
        ),
    },
    {
        "Referer": "https://m.lottery.gov.cn/",
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/152.0.0.0 Mobile Safari/537.36"
        ),
    },
)


@dataclass(frozen=True, slots=True)
class SourceCandidate:
    url: str
    game_no: str


def utcnow() -> datetime:
    return datetime.now(UTC)


def source_candidates(game: Game) -> tuple[SourceCandidate, ...]:
    base = settings.sporttery_history_url
    if game == Game.QXC:
        return (SourceCandidate(base, "04"),)
    legacy = base.replace(
        "getHistoryPageListV1.qry", "getHistoryPageListPlwV1.qry"
    )
    return (
        SourceCandidate(base, "37"),
        SourceCandidate(legacy, "350133"),
        SourceCandidate(base, "350133"),
    )


def _find_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        for key in ("list", "records", "rows"):
            value = payload.get(key)
            if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                return value
        for key in ("value", "data", "result"):
            if key in payload:
                rows = _find_rows(payload[key])
                if rows:
                    return rows
    return []


def _find_total_pages(payload: Any) -> int | None:
    if isinstance(payload, dict):
        for key in ("pages", "totalPages", "pageCount", "totalPage"):
            value = payload.get(key)
            if isinstance(value, int) and value > 0:
                return value
            if isinstance(value, str) and value.isdigit() and int(value) > 0:
                return int(value)
        for key in ("value", "data", "result"):
            if key in payload:
                pages = _find_total_pages(payload[key])
                if pages:
                    return pages
    return None


def _first_value(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _parse_row(game: Game, row: dict[str, Any], source_url: str) -> ParsedDraw:
    issue = _first_value(
        row,
        (
            "lotteryDrawNum",
            "lotteryDrawNumber",
            "drawNum",
            "termNo",
            "issue",
            "expect",
        ),
    )
    result = _first_value(
        row,
        (
            "lotteryDrawResult",
            "drawResult",
            "result",
            "openCode",
            "code",
        ),
    )
    raw_date = _first_value(
        row,
        (
            "lotteryDrawTime",
            "drawTime",
            "drawDate",
            "date",
            "openTime",
        ),
    )
    if not issue or not result or not raw_date:
        raise ValueError("Official response row is missing issue, result, or draw date")
    parsed_date = _parse_date(raw_date)
    source_hash = hashlib.sha256(
        json.dumps(row, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return ParsedDraw(
        game=game,
        issue=issue,
        draw_date=parsed_date,
        full_result=result,
        digits=extract_first_four(result),
        rule_version=_rule_version(game, parsed_date),
        source_url=source_url,
        source_hash=source_hash,
        source_payload=row,
    )


class SportteryClient:
    def __init__(self) -> None:
        self.client = httpx.Client(
            timeout=settings.collector_timeout_seconds,
            follow_redirects=True,
            headers={
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
                "Cache-Control": "no-cache",
            },
        )

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> SportteryClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def fetch_page(
        self, game: Game, candidate: SourceCandidate, page_no: int
    ) -> FetchedPage:
        params = {
            "gameNo": candidate.game_no,
            "provinceId": 0,
            "pageSize": settings.collector_page_size,
            "isVerify": 1,
            "pageNo": page_no,
        }
        last_error: Exception | None = None
        for attempt in range(settings.collector_max_retries):
            try:
                profile = _REQUEST_HEADER_PROFILES[
                    attempt % len(_REQUEST_HEADER_PROFILES)
                ]
                response = self.client.get(
                    candidate.url,
                    params=params,
                    headers=profile,
                )
                response.raise_for_status()
                payload = response.json()
                rows = _find_rows(payload)
                if not rows and page_no == 1:
                    raise ValueError("Official endpoint returned no draw rows")
                parsed: list[ParsedDraw] = []
                for row in rows:
                    try:
                        parsed.append(_parse_row(game, row, str(response.url)))
                    except ValueError as exc:
                        logger.warning("skipping malformed official row: %s", exc)
                if rows and not parsed:
                    raise ValueError("Official rows were present but none could be parsed")
                return FetchedPage(
                    game=game,
                    source_url=str(response.url),
                    page_no=page_no,
                    response_hash=hashlib.sha256(response.content).hexdigest(),
                    total_pages=_find_total_pages(payload),
                    draws=tuple(parsed),
                )
            except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt + 1 < settings.collector_max_retries:
                    delay = min(8.0, 0.8 * (2**attempt)) + random.random() * 0.3
                    time.sleep(delay)
        raise RuntimeError(
            f"Failed official fetch game={game.value} page={page_no} "
            f"endpoint={candidate.url} gameNo={candidate.game_no}: {last_error}"
        ) from last_error


# ---------------------------------------------------------------------------
# 多源兜底链（第 4 项）：官方优先，失败后按 COLLECTOR_SOURCES 顺序轮询
# ---------------------------------------------------------------------------


class SportteryAdapter(BaseSourceAdapter):
    """官方源适配器：沿用 SportteryClient（分页 JSON API）。

    官方接口不支持按期号单查，因此 fetch_issues 返回空 dict——
    交叉核对时链会自动跳过它、试下一个源。注意：这里实例化的是
    模块级名字 SportteryClient，测试里 monkeypatch
    app.services.collector.SportteryClient 依然生效。
    """

    name = "sporttery"
    group = "official"
    history_mode = "recent"

    def __init__(self) -> None:
        self._client: SportteryClient | None = None

    def _get_client(self) -> SportteryClient:
        if self._client is None:
            self._client = SportteryClient()
        return self._client

    def fetch_page(
        self, game: Game, page_no: int, http: httpx.Client
    ) -> FetchedPage:
        client = self._get_client()
        last_error: Exception | None = None
        for candidate in source_candidates(game):
            try:
                return client.fetch_page(game, candidate, page_no)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        raise RuntimeError(
            f"Failed official fetch game={game.value} page={page_no}: {last_error}"
        ) from last_error

    def fetch_issues(
        self, game: Game, issues: set[str], http: httpx.Client
    ) -> dict[str, ParsedDraw]:
        return {}

    def matches_url(self, url: str) -> bool:
        return "sporttery.cn" in url

    def close(self) -> None:
        if self._client is not None:
            close = getattr(self._client, "close", None)
            if callable(close):
                close()
            self._client = None


#: 源注册表：官方 + 第三方。新源 = 适配器类 + 这里 1 行 + 顺序里加名字。
SOURCE_REGISTRY: dict[str, type[BaseSourceAdapter]] = {
    "sporttery": SportteryAdapter,
    **THIRD_PARTY_ADAPTER_CLASSES,
}


def source_group_for_url(url: str) -> str | None:
    """按 source_url 反推源所属的独立性分组（用于历史补核对分组）。"""
    for _name, adapter_cls in SOURCE_REGISTRY.items():
        adapter = adapter_cls()
        try:
            if adapter.matches_url(url):
                return adapter.group
        finally:
            adapter.close()
    return None


def build_source_chain(session: Session) -> list[BaseSourceAdapter]:
    """按 COLLECTOR_SOURCES 的顺序建链（每次采集任务建一次）。

    跳过三类源（只记日志，不报错）：配置里写错的未知名字、没填 Key
    的 Key 制源、正在冷却期的源（连续失败满阈值后自动降级）。
    全部跳过时抛错，任务会以清晰的错误失败，而不是静默成功。
    """
    health = load_source_health(session)
    now = utcnow()
    chain: list[BaseSourceAdapter] = []
    for name in settings.collector_sources_list:
        adapter_cls = SOURCE_REGISTRY.get(name)
        if adapter_cls is None:
            logger.warning(
                "collector_sources contains unknown source %r, skipping", name
            )
            continue
        adapter = adapter_cls()
        if adapter.needs_key and not adapter.has_key():
            logger.info(
                "source=%s skipped: no API key configured (set %s in .env)",
                name,
                {
                    "owlcloud": "OWLCLOUD_API_KEY",
                    "juhe": "JUHE_API_KEY",
                    "liuliu1": "LIULIU1_API_KEY",
                }.get(name, "API key"),
            )
            continue
        row = health.get(name)
        if source_in_cooldown(row, now):
            logger.warning(
                "source=%s skipped: in cooldown until %s "
                "(%d consecutive failures)",
                name,
                row.cooldown_until if row else None,
                row.consecutive_failures if row else 0,
            )
            continue
        chain.append(adapter)
    if not chain:
        raise ValueError(
            "没有可用的采集源：COLLECTOR_SOURCES 里的源全部被跳过"
            "（未知名字 / 未填 Key / 正在冷却），请检查 .env 配置"
        )
    return chain


def _shared_http_client() -> httpx.Client:
    """第三方源共用的 HTTP 客户端（浏览器 UA，见 sources.py 说明）。"""
    return httpx.Client(
        timeout=settings.collector_timeout_seconds,
        follow_redirects=True,
        headers={
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
        },
    )


def fetch_page_with_fallback(
    session: Session,
    chain: list[BaseSourceAdapter],
    game: Game,
    page_no: int,
    http: httpx.Client,
    *,
    preferred: BaseSourceAdapter | None = None,
) -> tuple[FetchedPage, BaseSourceAdapter]:
    """取一页：优先用 preferred（上一页成功的源），失败则按链顺序试其他源。

    第 1 页要求必须拿到非空数据（空页 = 该源没数，继续试下一个）；
    第 2 页起空页表示“没有更多数据”，直接返回（调用方 break）。
    每次尝试都记结构化日志与健康状态；全部源都失败才抛错。
    """
    ordered = list(chain)
    if preferred is not None and preferred in ordered:
        ordered.remove(preferred)
        ordered.insert(0, preferred)
    errors: list[str] = []
    for adapter in ordered:
        started = time.monotonic()
        try:
            page = adapter.fetch_page(game, page_no, http)
            latency_ms = int((time.monotonic() - started) * 1000)
            if page_no == 1 and not page.draws:
                logger.info(
                    "source=%s status=empty game=%s page=%d latency_ms=%d",
                    adapter.name,
                    game.value,
                    page_no,
                    latency_ms,
                )
                errors.append(f"{adapter.name}: empty page 1")
                continue
            record_source_attempt(
                session, adapter.name, ok=True, latency_ms=latency_ms
            )
            logger.info(
                "source=%s status=ok game=%s page=%d rows=%d latency_ms=%d",
                adapter.name,
                game.value,
                page_no,
                len(page.draws),
                latency_ms,
            )
            return page, adapter
        except Exception as exc:  # noqa: BLE001
            latency_ms = int((time.monotonic() - started) * 1000)
            record_source_attempt(
                session, adapter.name, ok=False, latency_ms=latency_ms, error=str(exc)
            )
            logger.warning(
                "source=%s status=fail game=%s page=%d latency_ms=%d error=%s",
                adapter.name,
                game.value,
                page_no,
                latency_ms,
                exc,
            )
            errors.append(f"{adapter.name}: {exc}")
    raise RuntimeError(
        f"All collector sources failed game={game.value} page={page_no}: "
        + "; ".join(errors)
    )


def _same_draw(left: ParsedDraw, right: ParsedDraw) -> bool:
    """两源对同一期的比对口径：日期 + 全部号码数字相同才算一致。"""
    return (
        left.draw_date == right.draw_date
        and result_digits(left.full_result) == result_digits(right.full_result)
    )


def crosscheck_draws(
    session: Session,
    game: Game,
    draws: list[ParsedDraw],
    primary_name: str,
    chain: list[BaseSourceAdapter],
    http: httpx.Client,
    *,
    max_check: int,
    max_single_queries: int,
) -> dict[str, Any]:
    """交叉核对：用链上另一个独立分组的源比对抽样期，一致的置 verified=True。

    规则（见核查记录 §4.2）：verified=True 当且仅当两个及以上相互
    独立的源对同一期（期号、日期、号码）完全一致；qxtool 与官方算
    同一上游，不算两源。只升级 False→True，永不降级；不一致的期
    不覆盖、不静默取后者，只记告警日志留待人工。找不到可用核对源
    时返回 checked=0，不报错（数据照常入库、verified 保持 False）。
    """
    result: dict[str, Any] = {"checked": 0, "verified": 0, "mismatched": []}
    if max_check <= 0 or not draws:
        return result
    primary_group = next(
        (a.group for a in chain if a.name == primary_name),
        primary_name,
    )
    sample = sorted(draws, key=lambda d: (d.draw_date, d.issue), reverse=True)[
        :max_check
    ]
    wanted = {draw.issue for draw in sample}
    by_issue = {draw.issue: draw for draw in sample}
    for adapter in chain:
        if adapter.name == primary_name or adapter.group == primary_group:
            continue
        # 核对成败也记健康：日常 recent 模式下 500.com/qxtool 几乎不会
        # 被用来取页，只在核对里出现；不记这里，它们的健康永远是空白。
        started = time.monotonic()
        try:
            if adapter.bulk_lookup:
                other = adapter.fetch_issues(game, wanted, http)
            elif adapter.single_lookup:
                other = adapter.fetch_issues(
                    game, set(sorted(wanted)[:max_single_queries]), http
                )
            else:
                continue
        except Exception as exc:  # noqa: BLE001
            record_source_attempt(
                session,
                adapter.name,
                ok=False,
                latency_ms=int((time.monotonic() - started) * 1000),
                error=f"crosscheck failed: {exc}",
            )
            logger.warning(
                "crosscheck source=%s failed game=%s: %s", adapter.name, game.value, exc
            )
            continue
        record_source_attempt(
            session,
            adapter.name,
            ok=True,
            latency_ms=int((time.monotonic() - started) * 1000),
        )
        if not other:
            continue
        matched: list[str] = []
        for issue, candidate in other.items():
            mine = by_issue.get(issue)
            if mine is None:
                continue
            result["checked"] += 1
            if _same_draw(mine, candidate):
                matched.append(issue)
            else:
                result["mismatched"].append(
                    {
                        "issue": issue,
                        "ours": f"{mine.draw_date} {mine.full_result}",
                        "theirs": f"{candidate.draw_date} {candidate.full_result}",
                        "source": adapter.name,
                    }
                )
                logger.warning(
                    "crosscheck mismatch game=%s issue=%s primary=%s "
                    "ours=%s %s theirs(%s)=%s %s (kept ours, verified stays False)",
                    game.value,
                    issue,
                    primary_name,
                    mine.draw_date,
                    mine.full_result,
                    adapter.name,
                    candidate.draw_date,
                    candidate.full_result,
                )
        if matched:
            session.execute(
                update(Draw)
                .where(
                    Draw.game == game.value,
                    Draw.issue.in_(matched),
                    Draw.verified.is_(False),
                )
                .values(verified=True)
            )
            session.commit()
            result["verified"] = len(matched)
            logger.info(
                "crosscheck game=%s primary=%s against=%s checked=%d verified=%d",
                game.value,
                primary_name,
                adapter.name,
                result["checked"],
                result["verified"],
            )
        return result
    return result


def verify_unverified_history(
    session: Session,
    game: Game,
    chain: list[BaseSourceAdapter],
    http: httpx.Client,
) -> dict[str, Any]:
    """历史补核对：把最近 N 天内 verified=False 的期重新拿第二源比对一次。

    每次采集成功后顺带跑（有界：天数与条数见 settings）。按这些期
    当初的来源分组，每组用另一个独立分组的源核对——同一上游的源
    不算数。永不抛错（核对失败只记日志），不影响本次采集任务的状态。
    """
    summary: dict[str, Any] = {"checked": 0, "verified": 0, "mismatched": []}
    days = settings.collector_verify_history_days
    limit = settings.collector_verify_history_limit
    if (
        not settings.collector_verify_crosscheck
        or days <= 0
        or limit <= 0
        or settings.collector_crosscheck_sample <= 0
    ):
        return summary
    cutoff = utcnow().date() - timedelta(days=days)
    rows = list(
        session.scalars(
            select(Draw)
            .where(
                Draw.game == game.value,
                Draw.verified.is_(False),
                Draw.draw_date >= cutoff,
            )
            .order_by(Draw.draw_date.desc(), Draw.issue.desc())
            .limit(limit)
        )
    )
    if not rows:
        return summary
    # 按当初的来源分组；组内期的 primary 就是该组，核对源由
    # crosscheck_draws 按“不同分组”挑。
    by_group: dict[str, list[ParsedDraw]] = {}
    for row in rows:
        group = source_group_for_url(row.source_url) or "unknown"
        by_group.setdefault(group, []).append(
            ParsedDraw(
                game=game,
                issue=row.issue,
                draw_date=row.draw_date,
                full_result=row.full_result,
                digits=row.digits,
                rule_version=row.rule_version,
                source_url=row.source_url,
                source_hash=row.source_hash,
                source_payload=row.source_payload,
            )
        )
    for group, group_draws in by_group.items():
        primary_name = next(
            (a.name for a in chain if a.group == group),
            group,
        )
        try:
            part = crosscheck_draws(
                session,
                game,
                group_draws,
                primary_name,
                chain,
                http,
                max_check=len(group_draws),
                max_single_queries=settings.collector_crosscheck_max_single_queries,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("history verify sweep failed game=%s: %s", game.value, exc)
            continue
        summary["checked"] += part["checked"]
        summary["verified"] += part["verified"]
        summary["mismatched"].extend(part["mismatched"])
    if summary["checked"]:
        logger.info(
            "history verify sweep game=%s checked=%d verified=%d",
            game.value,
            summary["checked"],
            summary["verified"],
        )
    return summary


def create_collector_job(
    session: Session,
    *,
    game: Game,
    max_pages: int,
    mode: CollectorMode | None = None,
) -> CollectorRun:
    config = effective_settings(session)
    if not 1 <= max_pages <= config.collector_hard_max_pages:
        raise ValueError(
            f"max_pages must be between 1 and {config.collector_hard_max_pages}"
        )
    selected_mode = mode or (
        CollectorMode.FULL
        if max_pages > config.scheduler_recent_pages
        else CollectorMode.RECENT
    )
    run = CollectorRun(
        game=game.value,
        mode=selected_mode.value,
        status=RunStatus.QUEUED.value,
        requested_pages=max_pages,
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def claim_next_collector_job(session: Session) -> uuid.UUID | None:
    run = session.scalar(
        select(CollectorRun)
        .where(CollectorRun.status == RunStatus.QUEUED.value)
        .order_by(CollectorRun.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if run is None:
        session.rollback()
        return None
    run.status = RunStatus.RUNNING.value
    run.started_at = utcnow()
    session.commit()
    return run.id


def _persist_page(
    session: Session, run: CollectorRun, page: FetchedPage
) -> tuple[int, int]:
    issues = [draw.issue for draw in page.draws]
    existing: set[str] = set()
    if issues:
        existing = set(
            session.scalars(
                select(Draw.issue).where(
                    Draw.game == page.game.value,
                    Draw.issue.in_(issues),
                )
            )
        )

    records = [
        {
            "game": draw.game.value,
            "issue": draw.issue,
            "draw_date": draw.draw_date,
            "full_result": draw.full_result,
            "p1": draw.digits[0],
            "p2": draw.digits[1],
            "p3": draw.digits[2],
            "p4": draw.digits[3],
            "rule_version": draw.rule_version,
            "source_url": draw.source_url,
            "source_hash": draw.source_hash,
            "source_payload": draw.source_payload,
            "verified": False,
            "fetched_at": utcnow(),
        }
        for draw in page.draws
    ]
    if records:
        insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
        statement = insert(Draw).values(records)
        statement = statement.on_conflict_do_update(
            index_elements=[Draw.game, Draw.issue],
            set_={
                "draw_date": statement.excluded.draw_date,
                "full_result": statement.excluded.full_result,
                "p1": statement.excluded.p1,
                "p2": statement.excluded.p2,
                "p3": statement.excluded.p3,
                "p4": statement.excluded.p4,
                "rule_version": statement.excluded.rule_version,
                "source_url": statement.excluded.source_url,
                "source_hash": statement.excluded.source_hash,
                "source_payload": statement.excluded.source_payload,
                "fetched_at": statement.excluded.fetched_at,
                "updated_at": utcnow(),
            },
        )
        session.execute(statement)

    session.add(
        SourceSnapshot(
            game=page.game.value,
            source_url=page.source_url,
            page_no=page.page_no,
            response_hash=page.response_hash,
            row_count=len(page.draws),
        )
    )
    inserted = len(set(issues) - existing)
    updated = len(set(issues) & existing)
    run.pages_fetched += 1
    run.rows_received += len(page.draws)
    run.rows_inserted += inserted
    run.rows_updated += updated
    session.commit()
    return inserted, updated


def process_collector_job(
    session: Session, run_id: uuid.UUID, *, allow_running: bool = False
) -> CollectorRun:
    with execution_lock(session, run_id, wait=allow_running) as acquired:
        if acquired:
            with configured_for(session):
                return _process_collector_job(session, run_id, allow_running=allow_running)
        run = session.get(CollectorRun, run_id)
        if run is None:
            raise ValueError("Collector job not found")
        return run


def _process_collector_job(
    session: Session, run_id: uuid.UUID, *, allow_running: bool
) -> CollectorRun:
    """执行一次采集任务（同步跑完整个采集过程）。

    重跑语义（与回测 process_backtest_job 对齐，只有 SUCCEEDED 才直接返回）：
    - QUEUED：正常执行。
    - FAILED：清掉错误与计数器、刷新 started_at 后重新执行。
    - SUCCEEDED：直接返回原记录，不静默重采。
    - RUNNING：默认直接返回原记录（可能正被 Worker 执行，不抢跑）；
      Worker 自己先 claim（置 RUNNING）再调本函数，因此 Worker 须传
      allow_running=True。run-now 路由不传该参数。
    """
    run = session.get(CollectorRun, run_id)
    if run is None:
        raise ValueError("Collector job not found")
    # 僵尸任务先回收：RUNNING 但 started_at 已超时（Worker 已死）时，
    # 在这里就地翻为 FAILED，下面按 FAILED 语义重跑；Worker 停了也能
    # 靠界面点一次 run-now 救回来。未超时则保持原样、不抢跑。
    if not allow_running:
        reclaim_stale_job_if_needed(session, run, kind="collector")
    if run.status == RunStatus.SUCCEEDED.value:
        return run
    if run.status == RunStatus.RUNNING.value and not allow_running:
        return run
    was_failed = run.status == RunStatus.FAILED.value
    if was_failed:
        run.pages_fetched = 0
        run.rows_received = 0
        run.rows_inserted = 0
        run.rows_updated = 0
        run.finished_at = None
    run.status = RunStatus.RUNNING.value
    run.started_at = utcnow() if was_failed else (run.started_at or utcnow())
    run.error_message = None
    session.commit()

    game = Game(run.game)
    chain: list[BaseSourceAdapter] = []
    try:
        chain = build_source_chain(session)
        selected: BaseSourceAdapter | None = None
        job_draws: list[ParsedDraw] = []
        with _shared_http_client() as http:
            first_page, selected = fetch_page_with_fallback(
                session, chain, game, 1, http
            )
            _persist_page(session, run, first_page)
            job_draws.extend(first_page.draws)
            total_limit = run.requested_pages
            if first_page.total_pages:
                total_limit = min(total_limit, first_page.total_pages)

            for page_no in range(2, total_limit + 1):
                if settings.collector_page_delay_seconds:
                    time.sleep(settings.collector_page_delay_seconds)
                page, selected = fetch_page_with_fallback(
                    session, chain, game, page_no, http, preferred=selected
                )
                if not page.draws:
                    break
                _persist_page(session, run, page)
                job_draws.extend(page.draws)

            # 写入时交叉核对 + 历史补核对（第 4 项盘活 verified 字段）。
            # 两者都是 best-effort：核对本身失败不影响本次任务成功。
            if selected is not None and settings.collector_verify_crosscheck:
                try:
                    crosscheck_draws(
                        session,
                        game,
                        job_draws,
                        selected.name,
                        chain,
                        http,
                        max_check=settings.collector_crosscheck_sample,
                        max_single_queries=settings.collector_crosscheck_max_single_queries,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("crosscheck failed game=%s: %s", game.value, exc)
                try:
                    verify_unverified_history(session, game, chain, http)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "history verify sweep failed game=%s: %s", game.value, exc
                    )

        run = session.get(CollectorRun, run_id)
        if run is None:  # pragma: no cover
            raise RuntimeError("Collector job disappeared")
        run.status = RunStatus.SUCCEEDED.value
        run.finished_at = utcnow()
        session.commit()
        session.refresh(run)
        return run
    except Exception as exc:
        session.rollback()
        failed = session.get(CollectorRun, run_id)
        if failed is None:
            raise
        failed.status = RunStatus.FAILED.value
        failed.error_message = str(exc)[:4000]
        failed.finished_at = utcnow()
        session.commit()
        logger.exception("collector job %s failed", run_id)
        return failed
    finally:
        for adapter in chain:
            with contextlib.suppress(Exception):
                adapter.close()
