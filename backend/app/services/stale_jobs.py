"""Worker 僵尸任务回收（第 3 项）。

背景：Worker 被 kill -9 / 机器重启后，正在跑的任务永远卡在 RUNNING——
claim 只捞 QUEUED，run-now 对 RUNNING 又不抢跑，界面上无法恢复。

做法（保持简单，不引入 heartbeat 心跳线程）：只看 ``started_at``。
RUNNING 超过按任务类型配置的阈值（settings 里
``collector_stale_running_timeout_seconds`` / ``backtest_stale_running_timeout_seconds``）
即视为 Worker 已死，回收为 FAILED，error_message 写明可重跑；之后
run-now 按 FAILED 语义重新执行，前端已有的重跑按钮即可接住。

回收的触发点有两个，共用同一段判断逻辑：
- Worker 每次 claim 之前顺带跑一次批量回收（:func:`reclaim_stale_running_jobs`）；
- ``process_collector_job`` / ``process_backtest_job`` 入口处先对本任务做一次
  单行回收（:func:`reclaim_stale_job_if_needed`），这样即使 Worker 全停，
  用户在界面上点一次重跑也能把僵尸任务救回来。

幂等与并发安全：只对 status=RUNNING 的行下手，回收后状态变为 FAILED，
第二次跑自然找不到它；批量回收用 ``FOR UPDATE SKIP LOCKED`` 认领，
两个 Worker 同时回收时同一行只会被其中一个拿到。单行回收先对本行加
行锁再判断，两个 run-now 同时点同一僵尸任务时只有一个能抢到锁先执行。
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.enums import RunStatus
from app.models import BacktestJob, CollectorRun

logger = logging.getLogger(__name__)

JobKind = Literal["collector", "backtest"]

_TIMEOUT_ATTR: dict[JobKind, str] = {
    "collector": "collector_stale_running_timeout_seconds",
    "backtest": "backtest_stale_running_timeout_seconds",
}

_MODEL: dict[JobKind, type[CollectorRun] | type[BacktestJob]] = {
    "collector": CollectorRun,
    "backtest": BacktestJob,
}


def _lock_key(job_id: uuid.UUID) -> int:
    return int.from_bytes(job_id.bytes[:8], "big", signed=True)


@contextmanager
def execution_lock(
    session: Session, job_id: uuid.UUID, *, wait: bool,
) -> Iterator[bool]:
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        yield True
        return
    engine = bind.engine
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        key = _lock_key(job_id)
        if wait:
            connection.execute(select(func.pg_advisory_lock(key)))
            acquired = True
        else:
            acquired = bool(connection.scalar(select(func.pg_try_advisory_lock(key))))
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    connection.execute(select(func.pg_advisory_unlock(key)))
                except Exception:
                    connection.invalidate()
                    logger.exception("Could not release execution lock for %s", job_id)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def timeout_seconds(kind: JobKind) -> int:
    return int(getattr(settings, _TIMEOUT_ATTR[kind]))


def is_stale(
    started_at: datetime | None,
    created_at: datetime | None,
    timeout: int,
    now: datetime,
) -> bool:
    """started_at 超过阈值即僵尸；started_at 为空时退回用 created_at 判断。"""
    reference = started_at or created_at
    if reference is None:
        return False
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    return reference < now - timedelta(seconds=timeout)


def _mark_stale(
    row: CollectorRun | BacktestJob, timeout: int, now: datetime
) -> None:
    row.status = RunStatus.FAILED.value
    row.error_message = (
        "Worker 超时未完成，已回收为可重跑"
        f"（started_at={row.started_at!s}，超过 {timeout} 秒未完成；"
        "Worker 可能已被 kill 或机器已重启，请用 run-now 重跑）"
    )
    row.finished_at = now


def reclaim_stale_running_jobs(
    session: Session, *, now: datetime | None = None
) -> dict[str, int]:
    """批量回收全部僵尸任务，返回按类型计的回收数量。

    由 Worker 每次 claim 之前调用。只读 RUNNING 行、只改超时行，空跑
    时不写库；同一行被回收后即变为 FAILED，再调也不会重复计数。
    """
    current = now or utcnow()
    counts: dict[str, int] = {"collector": 0, "backtest": 0}
    if settings.portable_mode:
        return counts
    for kind in ("collector", "backtest"):
        kind_literal: JobKind = kind  # type: ignore[assignment]
        model = _MODEL[kind_literal]
        limit = timeout_seconds(kind_literal)
        cutoff = current - timedelta(seconds=limit)
        rows = list(
            session.scalars(
                select(model)
                .where(
                    model.status == RunStatus.RUNNING.value,
                    or_(
                        model.started_at < cutoff,
                        and_(
                            model.started_at.is_(None),
                            model.created_at < cutoff,
                        ),
                    ),
                )
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            if session.get_bind().dialect.name == "postgresql" and not session.scalar(
                select(func.pg_try_advisory_xact_lock(_lock_key(row.id)))
            ):
                continue
            _mark_stale(row, limit, current)
            counts[kind] += 1
            logger.warning(
                "reclaimed stale %s job %s (started_at=%s)",
                kind,
                row.id,
                row.started_at,
            )
        if rows:
            session.commit()
    return counts


def reclaim_stale_job_if_needed(
    session: Session,
    job: CollectorRun | BacktestJob,
    *,
    kind: JobKind,
    now: datetime | None = None,
) -> bool:
    """对单个任务做僵尸判断：超时则就地回收为 FAILED，返回 True。

    先对本行加行锁（FOR UPDATE）再判断，避免两个 run-now 并发重跑
    同一僵尸任务。本函数只改内存状态、不提交，由调用方按正常流程
    提交（process_* 入口随后就会 commit）；未超时时什么都不做。
    """
    current = now or utcnow()
    if settings.portable_mode:
        return False
    model = _MODEL[kind]
    locked = session.scalar(
        select(model)
        .where(model.id == job.id)
        .with_for_update()
    )
    if locked is None or locked.status != RunStatus.RUNNING.value:
        return False
    limit = timeout_seconds(kind)
    if not is_stale(locked.started_at, locked.created_at, limit, current):
        return False
    _mark_stale(locked, limit, current)
    logger.warning(
        "reclaimed stale %s job %s on entry (started_at=%s)",
        kind,
        job.id,
        locked.started_at,
    )
    return True
