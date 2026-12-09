import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select, update

from app.api.deps import DbSession, require_admin
from app.core.config import settings
from app.core.enums import RunStatus
from app.models import CollectorRun, SourceHealth
from app.schemas.common import CollectorRunOut, CollectRequest, SourceStatusOut
from app.services.collector import (
    SOURCE_REGISTRY,
    create_collector_job,
    process_collector_job,
    utcnow,
)
from app.services.sources import load_source_health, source_in_cooldown
from app.services.preferences import configured_for, runtime_settings

router = APIRouter(prefix="/collectors", tags=["collectors"])


@router.get("/sources", response_model=list[SourceStatusOut])
def list_sources(session: DbSession):
    with configured_for(session):
        return source_status(session)


def source_status(session):
    """各采集源的健康状态（第 4 项）：顺序、开关、冷却、最近成功/失败。

    状态来自 source_health 表（Worker 与 API 两进程共见），没跑过
    的源显示默认值。Key 只返回“有没有配”，不返回 Key 本身。
    """
    health = load_source_health(session)
    now = utcnow()
    configured = runtime_settings.collector_sources_list
    out: list[SourceStatusOut] = []
    for name in configured:
        adapter_cls = SOURCE_REGISTRY.get(name)
        if adapter_cls is None:
            out.append(
                SourceStatusOut(
                    name=name,
                    group="unknown",
                    history_mode="unknown",
                    needs_key=False,
                    has_key=False,
                    enabled=False,
                    status_detail="配置里的未知源名，链里没有这个源",
                    consecutive_failures=0,
                    in_cooldown=False,
                    cooldown_until=None,
                    last_success_at=None,
                    last_failure_at=None,
                    last_error=None,
                    last_latency_ms=None,
                )
            )
            continue
        adapter = adapter_cls()
        row: SourceHealth | None = health.get(name)
        in_cooldown = source_in_cooldown(row, now)
        if adapter.needs_key and not adapter.has_key():
            enabled, detail = False, "未填 Key，已跳过（在 .env 里填 Key 后重启生效）"
        elif in_cooldown:
            enabled, detail = False, "连续失败满阈值，正在冷却期"
        else:
            enabled, detail = True, "启用中"
        out.append(
            SourceStatusOut(
                name=name,
                group=adapter.group,
                history_mode=adapter.history_mode,
                needs_key=adapter.needs_key,
                has_key=adapter.has_key(),
                enabled=enabled,
                status_detail=detail,
                consecutive_failures=row.consecutive_failures if row else 0,
                in_cooldown=in_cooldown,
                cooldown_until=row.cooldown_until if row else None,
                last_success_at=row.last_success_at if row else None,
                last_failure_at=row.last_failure_at if row else None,
                last_error=row.last_error if row else None,
                last_latency_ms=row.last_latency_ms if row else None,
            )
        )
        adapter.close()
    return out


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


@router.delete("/runs/{run_id}", dependencies=[Depends(require_admin)])
def delete_collector_run(run_id: uuid.UUID, session: DbSession):
    removed = session.scalar(
        delete(CollectorRun).where(
            CollectorRun.id == run_id,
            CollectorRun.status.in_([RunStatus.SUCCEEDED.value, RunStatus.FAILED.value]),
        ).returning(CollectorRun.id)
    )
    if removed is None:
        if session.get(CollectorRun, run_id) is None:
            raise HTTPException(404, "该采集记录不存在。")
        raise HTTPException(409, "请等任务结束后再删除。")
    session.commit()
    return {"deleted": True}


@router.post(
    "/sync",
    response_model=CollectorRunOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def sync_official_history(payload: CollectRequest, session: DbSession):
    if settings.demo_mode:
        raise HTTPException(409, "示例模式不采集真实数据，请重启正式模式后同步。")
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
    if settings.portable_mode or settings.queue_retries:
        session.execute(
            update(CollectorRun)
            .where(CollectorRun.id == run_id, CollectorRun.status == RunStatus.FAILED.value)
            .values(
                status=RunStatus.QUEUED.value, started_at=None, finished_at=None,
                error_message=None, pages_fetched=0, rows_received=0,
                rows_inserted=0, rows_updated=0,
            )
        )
        session.commit()
        session.refresh(run)
        return run
    return process_collector_job(session, run_id)
