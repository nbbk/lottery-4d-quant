import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import DbSession, require_admin
from app.models import BacktestJob
from app.schemas.common import BacktestCreate, BacktestJobOut
from app.services.backtest import create_backtest_job, list_backtest_jobs, process_backtest_job

router = APIRouter(prefix="/backtests", tags=["backtests"])


@router.get("", response_model=list[BacktestJobOut])
def get_backtests(session: DbSession, limit: int = Query(default=50, ge=1, le=200)):
    return list_backtest_jobs(session, limit)


@router.get("/{job_id}", response_model=BacktestJobOut)
def get_backtest(job_id: uuid.UUID, session: DbSession):
    job = session.get(BacktestJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job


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
    return process_backtest_job(session, job_id)
