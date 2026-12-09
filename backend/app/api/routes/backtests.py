import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import DbSession, require_admin
from app.core.config import settings
from app.core.enums import MarketMask, RunStatus
from sqlalchemy import delete, update
from app.models import BacktestJob
from app.schemas.common import (
    BacktestCreate,
    BacktestJobOut,
    BacktestResultList,
)
from app.services.backtest import (
    create_backtest_job,
    list_backtest_jobs,
    list_backtest_results,
    process_backtest_job,
)

router = APIRouter(prefix="/backtests", tags=["backtests"])


@router.get("", response_model=list[BacktestJobOut])
def get_backtests(
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return list_backtest_jobs(session, limit, offset)


@router.get("/{job_id}", response_model=BacktestJobOut)
def get_backtest(job_id: uuid.UUID, session: DbSession):
    job = session.get(BacktestJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job


@router.delete("/{job_id}", dependencies=[Depends(require_admin)])
def delete_backtest(job_id: uuid.UUID, session: DbSession):
    removed = session.scalar(
        delete(BacktestJob).where(
            BacktestJob.id == job_id,
            BacktestJob.status.in_([RunStatus.SUCCEEDED.value, RunStatus.FAILED.value]),
        ).returning(BacktestJob.id)
    )
    if removed is None:
        if session.get(BacktestJob, job_id) is None:
            raise HTTPException(404, "该回测任务不存在。")
        raise HTTPException(409, "请等任务结束后再删除。")
    session.commit()
    return {"deleted": True}


@router.get("/{job_id}/results", response_model=BacktestResultList)
def get_backtest_results(
    job_id: uuid.UUID,
    session: DbSession,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    mask: MarketMask | None = None,
    k: int | None = Query(default=None, ge=1, le=10_000),
    newest: bool = False,
):
    job = session.get(BacktestJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    items, total = list_backtest_results(
        session, job_id, limit, offset,
        mask=mask.value if mask else None, k=k, newest=newest,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post(
    "",
    response_model=BacktestJobOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_backtest(payload: BacktestCreate, session: DbSession):
    try:
        return create_backtest_job(
            session,
            game=payload.game,
            model_name=payload.model_name.value,
            parameters=payload.parameters,
            min_train_size=payload.min_train_size,
            max_targets=payload.max_targets,
            k_values=payload.k_values,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/{job_id}/run-now",
    response_model=BacktestJobOut,
    dependencies=[Depends(require_admin)],
)
def run_backtest_now(job_id: uuid.UUID, session: DbSession):
    job = session.get(BacktestJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    if settings.portable_mode or settings.queue_retries:
        session.execute(
            update(BacktestJob)
            .where(BacktestJob.id == job_id, BacktestJob.status == RunStatus.FAILED.value)
            .values(
                status=RunStatus.QUEUED.value, started_at=None, finished_at=None,
                error_message=None, progress_current=0, progress_total=0,
            )
        )
        session.commit()
        session.refresh(job)
        return job
    return process_backtest_job(session, job_id)
