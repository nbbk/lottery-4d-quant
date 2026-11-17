from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.enums import CollectorMode, Game, RunStatus
from app.models import CollectorRun, Draw, SourceSnapshot
from app.services.stale_jobs import reclaim_stale_job_if_needed

logger = logging.getLogger(__name__)

_QXC_CURRENT_RULE_FIRST_DRAW = date(2020, 10, 13)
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
    return datetime.now(timezone.utc)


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


def _parse_date(raw: str) -> date:
    value = raw.strip().replace("/", "-")
    value = value.split("T", 1)[0].split(" ", 1)[0]
    for pattern in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported draw date: {raw!r}")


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


def _rule_version(game: Game, draw_date: date) -> str:
    if game == Game.P5:
        return "p5-current"
    return (
        "qxc-current"
        if draw_date >= _QXC_CURRENT_RULE_FIRST_DRAW
        else "qxc-pre-2020-reform"
    )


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


def create_collector_job(
    session: Session,
    *,
    game: Game,
    max_pages: int,
    mode: CollectorMode | None = None,
) -> CollectorRun:
    if not 1 <= max_pages <= settings.collector_hard_max_pages:
        raise ValueError(
            f"max_pages must be between 1 and {settings.collector_hard_max_pages}"
        )
    selected_mode = mode or (
        CollectorMode.FULL
        if max_pages > settings.scheduler_recent_pages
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
        statement = insert(Draw).values(records)
        statement = statement.on_conflict_do_update(
            constraint="uq_draws_game_issue",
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
    candidates = source_candidates(game)
    selected: SourceCandidate | None = None
    try:
        with SportteryClient() as client:
            first_page: FetchedPage | None = None
            errors: list[str] = []
            for candidate in candidates:
                try:
                    first_page = client.fetch_page(game, candidate, 1)
                    selected = candidate
                    break
                except Exception as exc:  # noqa: BLE001
                    errors.append(str(exc))
            if first_page is None or selected is None:
                raise RuntimeError("; ".join(errors) or "No official endpoint succeeded")

            _persist_page(session, run, first_page)
            total_limit = run.requested_pages
            if first_page.total_pages:
                total_limit = min(total_limit, first_page.total_pages)

            for page_no in range(2, total_limit + 1):
                if settings.collector_page_delay_seconds:
                    time.sleep(settings.collector_page_delay_seconds)
                page = client.fetch_page(game, selected, page_no)
                if not page.draws:
                    break
                _persist_page(session, run, page)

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
