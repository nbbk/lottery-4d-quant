import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import DbSession, require_admin
from app.models import CollectorRun
from app.schemas.common import CollectRequest, CollectorRunOut
from app.services.collector import create_collector_job, process_collector_job

router = APIRouter(prefix="/collectors", tags=["collectors"])


@router.get("/runs", response_model=list[CollectorRunOut])
def list_runs(
    session: DbSession,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return list(
        session.scalars(
            select(CollectorRun)
            .order_by(CollectorRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )


@router.post(
    "/sync",
    response_model=CollectorRunOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def sync_official_history(payload: CollectRequest, session: DbSession):
    try:
        return create_collector_job(
            session,
            game=payload.game,
            max_pages=payload.max_pages,
            mode=payload.mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/runs/{run_id}/run-now",
    response_model=CollectorRunOut,
    dependencies=[Depends(require_admin)],
)
def run_now(run_id: uuid.UUID, session: DbSession):
    run = session.get(CollectorRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="collector job not found")
    return process_collector_job(session, run_id)
