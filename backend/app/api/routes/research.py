import uuid

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import DbSession, require_admin
from app.core.enums import ModelName
from app.schemas.common import ModelRunOut, ReplayOut, ReplayRequest
from app.services.replay import (
    get_replay_run,
    list_replay_runs,
    run_historical_replay,
)

router = APIRouter(prefix="/research", tags=["research"])

MODEL_DESCRIPTIONS = {
    ModelName.UNIFORM.value: "均匀随机基准；所有四位号码概率相同。",
    ModelName.BAYESIAN_POSITION.value: "四个位置分别进行拉普拉斯/狄利克雷平滑。",
    ModelName.DECAY_POSITION.value: "近期样本权重更高的指数衰减位置频率模型。",
    ModelName.PAIRWISE_BAYESIAN.value: "位置边际分布叠加六组两位联合关系的平滑修正。",
}


@router.get("/models")
def list_models() -> dict:
    return {
        "models": [
            {"name": item.value, "description": MODEL_DESCRIPTIONS[item.value]}
            for item in ModelName
        ],
        "notice": "模型仅供历史样本外研究，不生成未来期投注建议。",
    }


@router.get("/runs", response_model=list[ModelRunOut])
def list_runs(
    session: DbSession,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return list_replay_runs(session, limit, offset)


@router.get("/runs/{run_id}", response_model=ReplayOut)
def get_run(run_id: uuid.UUID, session: DbSession) -> dict:
    try:
        return get_replay_run(session, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/replay",
    response_model=ReplayOut,
    dependencies=[Depends(require_admin)],
)
def replay(payload: ReplayRequest, session: DbSession) -> dict:
    try:
        return run_historical_replay(
            session,
            game=payload.game,
            target_issue=payload.target_issue,
            model_name=payload.model_name.value,
            parameters=payload.parameters,
            min_train_size=payload.min_train_size,
            k_values=payload.k_values,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
