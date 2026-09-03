from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import Game
from app.models import BacktestJob, CollectorRun, Draw
from app.quant.types import DrawVector


def list_draws(
    session: Session,
    *,
    game: Game,
    page: int = 1,
    page_size: int = 50,
    issue: str | None = None,
) -> tuple[list[Draw], int]:
    filters = [Draw.game == game.value]
    if issue:
        filters.append(Draw.issue.ilike(f"%{issue.strip()}%"))
    total = int(session.scalar(select(func.count(Draw.id)).where(*filters)) or 0)
    rows = list(
        session.scalars(
            select(Draw)
            .where(*filters)
            .order_by(Draw.draw_date.desc(), Draw.issue.desc(), Draw.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return rows, total


def load_draw_vectors(session: Session, game: Game) -> list[DrawVector]:
    rows = list(
        session.scalars(
            select(Draw)
            .where(Draw.game == game.value)
            .order_by(Draw.draw_date.asc(), Draw.issue.asc(), Draw.id.asc())
        )
    )
    return [
        DrawVector(issue=row.issue, draw_date=row.draw_date, digits=row.digits)
        for row in rows
    ]


def position_frequencies(session: Session, game: Game) -> dict[str, list[dict[str, Any]]]:
    rows = list(
        session.execute(
            select(Draw.p1, Draw.p2, Draw.p3, Draw.p4).where(Draw.game == game.value)
        )
    )
    result: dict[str, list[dict[str, Any]]] = {}
    total = len(rows)
    for index, label in enumerate(("P1", "P2", "P3", "P4")):
        counts = [0] * 10
        for row in rows:
            counts[int(row[index])] += 1
        result[label] = [
            {
                "digit": digit,
                "count": count,
                "frequency": count / total if total else 0.0,
                "uniform_delta": count / total - 0.1 if total else 0.0,
            }
            for digit, count in enumerate(counts)
        ]
    return result


def dashboard_overview(session: Session) -> dict[str, Any]:
    counts: dict[str, int] = {}
    coverage: dict[str, dict[str, Any]] = {}
    latest_draws: list[dict[str, Any]] = []

    for game in Game:
        count, earliest, latest, unverified = session.execute(
            select(
                func.count(Draw.id),
                func.min(Draw.draw_date),
                func.max(Draw.draw_date),
                func.count(Draw.id).filter(Draw.verified.is_(False)),
            ).where(Draw.game == game.value)
        ).one()
        counts[game.value] = int(count or 0)
        coverage[game.value] = {
            "earliest": earliest,
            "latest": latest,
            "unverified": int(unverified or 0),
        }
        newest = list(
            session.scalars(
                select(Draw)
                .where(Draw.game == game.value)
                .order_by(Draw.draw_date.desc(), Draw.issue.desc())
                .limit(5)
            )
        )
        latest_draws.extend(
            {
                "game": row.game,
                "issue": row.issue,
                "draw_date": row.draw_date,
                "four": row.four,
                "full_result": row.full_result,
            }
            for row in newest
        )

    latest_draws.sort(key=lambda row: (row["draw_date"], row["issue"]), reverse=True)
    jobs = list(
        session.scalars(
            select(BacktestJob).order_by(BacktestJob.created_at.desc()).limit(8)
        )
    )
    last_collector = session.scalar(
        select(CollectorRun).order_by(CollectorRun.created_at.desc()).limit(1)
    )
    return {
        "counts": counts,
        "coverage": coverage,
        "latest_draws": latest_draws[:10],
        "recent_jobs": [
            {
                "id": str(job.id),
                "game": job.game,
                "model_name": job.model_name,
                "status": job.status,
                "progress_current": job.progress_current,
                "progress_total": job.progress_total,
                "created_at": job.created_at,
            }
            for job in jobs
        ],
        "last_collector": (
            {
                "game": last_collector.game,
                "status": last_collector.status,
                "finished_at": last_collector.finished_at,
            }
            if last_collector
            else None
        ),
        "research_notice": (
            "仅用于官方历史开奖数据、随机性研究和滚动样本外回测；"
            "系统不生成未来期投注号码，不含下注、赔率或结算功能。"
        ),
    }
