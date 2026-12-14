from __future__ import annotations

import logging
import uuid
from hashlib import sha256
from collections.abc import Sequence
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.enums import (
    ALL_K_VALUES, ENSEMBLE_MIN_TRAIN, Game, MarketMask, ModelName, RunStatus, market_tiers,
)
from app.models import BacktestJob, BacktestResult, Draw
from app.quant.markets import actual_candidate, actual_rank, market_views
from app.quant.metrics import MetricAccumulator
from app.quant.models import build_distribution, walk_forward_distributions
from app.quant.types import DrawVector
from app.services.stale_jobs import execution_lock, reclaim_stale_job_if_needed

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_k_values(values: Sequence[int]) -> list[int]:
    normalized = sorted({int(value) for value in values if int(value) > 0})
    if not normalized:
        raise ValueError("k_values must contain positive integers")
    if normalized[-1] > 10_000:
        raise ValueError("k_values cannot exceed the EXACT4 candidate space")
    return normalized


def create_backtest_job(
    session: Session,
    *,
    game: Game,
    model_name: str,
    parameters: dict[str, Any] | None,
    min_train_size: int,
    max_targets: int | None,
    k_values: Sequence[int] = ALL_K_VALUES,
) -> BacktestJob:
    name = "ensemble" if model_name == "ensemble" else ModelName(model_name)
    normalized_k = _normalize_k_values(k_values)
    if min_train_size < 30:
        raise ValueError("min_train_size must be at least 30")
    if max_targets is not None and not 10 <= max_targets <= settings.backtest_hard_max_targets:
        raise ValueError(
            f"max_targets must be between 10 and {settings.backtest_hard_max_targets}"
        )
    if name == "ensemble":
        if min_train_size < ENSEMBLE_MIN_TRAIN:
            raise ValueError("综合四种模型至少需要 100 期训练数据。")
        if parameters:
            raise ValueError("综合四种模型固定使用四个单模型的默认参数，参数请留空。")
    elif name != ModelName.UNIFORM:
        dummy = [DrawVector("dummy", date(2020, 1, 1), (0, 0, 0, 0))]
        build_distribution(name, dummy, parameters)

    job = BacktestJob(
        game=game.value,
        model_name=str(name),
        parameters=parameters or {},
        min_train_size=min_train_size,
        k_values=normalized_k,
        max_targets=max_targets,
        status=RunStatus.QUEUED.value,
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def list_backtest_jobs(
    session: Session, limit: int = 50, offset: int = 0
) -> list[BacktestJob]:
    return list(
        session.scalars(
            select(BacktestJob)
            .order_by(BacktestJob.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )


def list_backtest_results(
    session: Session, job_id: uuid.UUID, limit: int = 100, offset: int = 0,
    *, mask: str | None = None, k: int | None = None, newest: bool = False,
) -> tuple[list[BacktestResult], int]:
    filters = [BacktestResult.job_id == job_id]
    if mask is not None:
        filters.append(BacktestResult.mask == mask)
    if k is not None:
        filters.append(BacktestResult.k == k)
    order = (
        (BacktestResult.target_date.desc(), BacktestResult.target_issue.desc())
        if newest else (BacktestResult.target_issue.asc(),)
    )
    total = (
        session.scalar(
            select(func.count())
            .select_from(BacktestResult)
            .where(*filters)
        )
        or 0
    )
    items = list(
        session.scalars(
            select(BacktestResult)
            .where(*filters)
            .order_by(
                *order,
                BacktestResult.market.asc(),
                BacktestResult.mask.asc(),
                BacktestResult.k.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def claim_next_backtest_job(session: Session) -> uuid.UUID | None:
    job = session.scalar(
        select(BacktestJob)
        .where(BacktestJob.status == RunStatus.QUEUED.value)
        .order_by(BacktestJob.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if job is None:
        session.rollback()
        return None
    job.status = RunStatus.RUNNING.value
    job.started_at = utcnow()
    session.commit()
    return job.id


def process_backtest_job(
    session: Session, job_id: uuid.UUID, *, allow_running: bool = False
) -> BacktestJob:
    with execution_lock(session, job_id, wait=allow_running) as acquired:
        if acquired:
            return _process_backtest_job(session, job_id, allow_running=allow_running)
        job = session.get(BacktestJob, job_id)
        if job is None:
            raise ValueError("Backtest job not found")
        return job


def _process_backtest_job(
    session: Session, job_id: uuid.UUID, *, allow_running: bool
) -> BacktestJob:
    """执行一次回测任务（同步跑完）。

    重跑语义（与采集 process_collector_job 对齐）：
    - QUEUED：正常执行。
    - FAILED：删旧结果、清 error/summary/进度后重新执行。
    - SUCCEEDED：直接返回原记录，不静默重算。
    - RUNNING：默认直接返回原记录（可能正被 Worker 执行，不抢跑）；
      Worker 自己先 claim（置 RUNNING）再调本函数，因此 Worker 须传
      allow_running=True。run-now 路由不传该参数。
    - RUNNING 但 started_at 已超时：视为僵尸任务，先回收为 FAILED 再
      按 FAILED 语义重跑（见 services/stale_jobs）。
    """
    job = session.get(BacktestJob, job_id)
    if job is None:
        raise ValueError("Backtest job not found")
    if not allow_running:
        reclaim_stale_job_if_needed(session, job, kind="backtest")
    if job.status == RunStatus.SUCCEEDED.value:
        return job
    if job.status == RunStatus.RUNNING.value and not allow_running:
        return job

    job.status = RunStatus.RUNNING.value
    job.started_at = job.started_at or utcnow()
    job.finished_at = None
    job.error_message = None
    job.summary = None
    job.progress_current = 0
    session.execute(delete(BacktestResult).where(BacktestResult.job_id == job.id))
    session.commit()

    try:
        game = Game(job.game)
        draws = list(
            session.scalars(
                select(Draw)
                .where(Draw.game == game.value)
                .order_by(Draw.draw_date.asc(), Draw.issue.asc(), Draw.id.asc())
            )
        )
        if len(draws) <= job.min_train_size:
            raise ValueError(
                f"需要超过 {job.min_train_size} 期数据，当前只有 {len(draws)} 期"
            )
        target_indices = list(range(job.min_train_size, len(draws)))
        limit = job.max_targets or settings.backtest_hard_max_targets
        target_indices = target_indices[-limit:]
        job.progress_total = len(target_indices)
        session.commit()

        vectors = [
            DrawVector(issue=row.issue, draw_date=row.draw_date, digits=row.digits)
            for row in draws
        ]
        k_values = _normalize_k_values(job.k_values)
        tiers = {mask.value: market_tiers(mask, k_values) for mask in MarketMask}
        accumulators: dict[tuple[str, str, int], MetricAccumulator] = {}
        pending: list[BacktestResult] = []

        distributions = walk_forward_distributions(job.model_name, vectors, target_indices, job.parameters)
        targets = zip(target_indices, distributions, strict=True)
        for completed, (target_index, distribution) in enumerate(targets, start=1):
            target = draws[target_index]
            for view in market_views(distribution, target.digits):
                levels = tiers[view.mask.value]
                if not levels:
                    continue
                # Tied candidates have the same mass. Only the actual rank needs
                # the stable label tie-break, not thousands of ranking objects.
                cumulative = np.cumsum(np.sort(view.values)[::-1][:max(levels)])
                rank = actual_rank(view.values, view.actual_index)
                actual = actual_candidate(view.mask, target.digits)
                for k in levels:
                    effective_k = min(k, view.candidate_space)
                    baseline = effective_k / view.candidate_space
                    selected_mass = float(cumulative[effective_k - 1])
                    hit = rank <= effective_k
                    key = (view.market, view.mask.value, k)
                    accumulator = accumulators.setdefault(
                        key, MetricAccumulator(baseline_probability=baseline)
                    )
                    accumulator.add(
                        hit=hit, actual_rank=rank, selected_mass=selected_mass
                    )
                    pending.append(
                        BacktestResult(
                            job_id=job.id,
                            target_issue=target.issue,
                            target_date=target.draw_date,
                            market=view.market,
                            mask=view.mask.value,
                            k=k,
                            hit=hit,
                            actual_candidate=actual,
                            actual_rank=rank,
                            baseline_probability=baseline,
                            selected_probability_mass=selected_mass,
                        )
                    )

            if completed % settings.backtest_commit_every == 0:
                session.add_all(pending)
                pending.clear()
                job.progress_current = completed
                session.commit()

        if pending:
            session.add_all(pending)
        job.progress_current = len(target_indices)

        metric_rows: list[dict[str, Any]] = []
        for (market, mask, k), accumulator in sorted(
            accumulators.items(), key=lambda item: (item[0][1], item[0][2])
        ):
            row = accumulator.summary()
            row.update({"market": market, "mask": mask, "k": k})
            metric_rows.append(row)

        bonferroni_alpha = 0.05 / max(1, len(metric_rows))
        confirmed = 0
        for row in metric_rows:
            row["bonferroni_alpha"] = bonferroni_alpha
            row["significant_after_bonferroni"] = bool(
                row["absolute_lift"] > 0
                and row["p_value_one_sided"] < bonferroni_alpha
            )
            confirmed += int(row["significant_after_bonferroni"])

        conclusion = (
            f"发现 {confirmed} 个通过 Bonferroni 校正的候选信号；"
            "仍需独立封闭样本复验，不能据此推断未来可盈利。"
            if confirmed
            else "未发现经多重检验校正后显著优于同覆盖量随机基准的信号。"
        )
        job.summary = {
            "data_sha256": sha256(
                "\n".join(
                    f"{draw.game}|{draw.issue}|{draw.draw_date}|{draw.rule_version}|{draw.source_hash}"
                    for draw in draws
                ).encode("utf-8")
            ).hexdigest(),
            "app_version": settings.app_version,
            "training_start": draws[0].draw_date.isoformat(),
            "target_start": draws[target_indices[0]].draw_date.isoformat(),
            "target_end": draws[target_indices[-1]].draw_date.isoformat(),
            "evaluated_targets": len(target_indices),
            "k_by_mask": tiers,
            "metric_count": len(metric_rows),
            "confirmed_signal_count": confirmed,
            "bonferroni_alpha": bonferroni_alpha,
            "metrics": metric_rows,
            "conclusion": conclusion,
            "warning": (
                "所有目标期均只使用此前数据；统计显著不等于存在稳定因果规律，"
                "也不构成任何投注建议。"
            ),
        }
        job.status = RunStatus.SUCCEEDED.value
        job.finished_at = utcnow()
        session.commit()
        session.refresh(job)
        return job
    except Exception as exc:
        session.rollback()
        failed = session.get(BacktestJob, job_id)
        if failed is None:
            raise
        failed.status = RunStatus.FAILED.value
        failed.error_message = str(exc)[:4000]
        failed.finished_at = utcnow()
        session.commit()
        logger.exception("backtest job %s failed", job_id)
        return failed
