from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import ALL_K_VALUES, DEFAULT_K_VALUES, Game, ModelName, market_tiers
from app.models import Draw, ModelRun, RankingEntry
from app.quant.markets import (
    MarketView,
    actual_candidate,
    actual_rank,
    market_views,
    top_ranked,
)
from app.quant.models import build_distribution
from app.quant.types import DrawVector, RankedCandidate


def _data_hash(draws: Sequence[DrawVector]) -> str:
    payload = [[draw.issue, draw.draw_date.isoformat(), *draw.digits] for draw in draws]
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _market_payload(
    view: MarketView,
    ranking: Sequence[RankedCandidate],
    rank: int,
    actual: str,
    k_values: Sequence[int],
) -> dict[str, Any]:
    """把一个市场视图算成 run_historical_replay 返回的 markets 元素形态。

    ranking 只含 Top max(k_values) 条（与落库的 RankingEntry 一致）；
    baseline/hit/selected_mass 由候选空间与累计概率质量推导，不依赖全量榜单。
    """
    cumulative = np.cumsum([item.probability for item in ranking])
    baseline_by_k: dict[str, float] = {}
    hit_by_k: dict[str, bool] = {}
    selected_mass_by_k: dict[str, float] = {}
    for k in k_values:
        effective_k = min(int(k), view.candidate_space)
        baseline_by_k[str(k)] = effective_k / view.candidate_space
        hit_by_k[str(k)] = rank <= effective_k
        selected_mass_by_k[str(k)] = float(cumulative[effective_k - 1])
    return {
        "market": view.market,
        "mask": view.mask.value,
        "candidate_space": view.candidate_space,
        "actual_candidate": actual,
        "actual_rank": rank,
        "baseline_by_k": baseline_by_k,
        "hit_by_k": hit_by_k,
        "selected_mass_by_k": selected_mass_by_k,
        "ranking": [
            {
                "candidate": item.candidate,
                "rank": item.rank,
                "probability": item.probability,
            }
            for item in ranking
        ],
    }


def _load_training_rows(
    session: Session, game: str, target_issue: str
) -> tuple[list[Draw], int | None]:
    rows = list(
        session.scalars(
            select(Draw)
            .where(Draw.game == game)
            .order_by(Draw.draw_date.asc(), Draw.issue.asc(), Draw.id.asc())
        )
    )
    target_index = next(
        (i for i, row in enumerate(rows) if row.issue == target_issue), None
    )
    return rows, target_index


def run_historical_replay(
    session: Session,
    *,
    game: Game,
    target_issue: str,
    model_name: str,
    parameters: dict[str, Any] | None = None,
    min_train_size: int = 100,
    k_values: Sequence[int] = ALL_K_VALUES,
) -> dict[str, Any]:
    name = ModelName(model_name)
    rows, target_index = _load_training_rows(session, game.value, target_issue)
    if target_index is None:
        raise ValueError("目标期号不存在于数据库中；历史回放不接受未来期号")
    if target_index < min_train_size:
        raise ValueError(
            f"目标期之前只有 {target_index} 期，少于最小训练样本 {min_train_size}"
        )

    target = rows[target_index]
    training_rows = rows[:target_index]
    training = [
        DrawVector(issue=row.issue, draw_date=row.draw_date, digits=row.digits)
        for row in training_rows
    ]
    distribution = build_distribution(name, training, parameters)
    normalized_k = sorted({int(k) for k in k_values if int(k) > 0})
    if not normalized_k:
        raise ValueError("k_values must contain at least one positive integer")

    run = ModelRun(
        game=game.value,
        target_issue=target.issue,
        model_name=name.value,
        model_version="v1",
        train_start_issue=training_rows[0].issue,
        train_end_issue=training_rows[-1].issue,
        train_size=len(training_rows),
        parameters=parameters or {},
        data_hash=_data_hash(training),
        locked=True,
    )
    session.add(run)
    session.flush()

    markets: list[dict[str, Any]] = []
    for view in market_views(distribution, target.digits):
        tiers = market_tiers(view.mask, normalized_k)
        ranking = top_ranked(view.values, view.labels, max(tiers, default=0))
        rank = actual_rank(view.values, view.actual_index)
        actual = actual_candidate(view.mask, target.digits)
        session.add_all(
            [
                RankingEntry(
                    model_run_id=run.id,
                    market=view.market,
                    mask=view.mask.value,
                    candidate=item.candidate,
                    rank=item.rank,
                    probability=item.probability,
                )
                for item in ranking
            ]
        )
        markets.append(
            _market_payload(view, ranking, rank, actual, tiers)
        )

    session.commit()
    session.refresh(run)
    return {
        "run_id": run.id,
        "game": game.value,
        "target_issue": target.issue,
        "target_date": target.draw_date,
        "actual_four": target.four,
        "model_name": name.value,
        "train_start_issue": training_rows[0].issue,
        "train_end_issue": training_rows[-1].issue,
        "train_size": len(training_rows),
        "generated_at": run.generated_at,
        "markets": markets,
        "warning": (
            "这是开奖已经发生后的历史伪实时回放：模型只读取目标期之前的数据。"
            "结果不能证明未来开奖可被预测。"
        ),
    }


def list_replay_runs(
    session: Session, limit: int = 30, offset: int = 0
) -> list[ModelRun]:
    return list(
        session.scalars(
            select(ModelRun)
            .order_by(ModelRun.generated_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )


def get_replay_run(session: Session, run_id: uuid.UUID) -> dict[str, Any]:
    """按 run_id 取回一次历史回放，与 POST /research/replay 同形态返回。

    榜单本身已持久化在 ranking_entries 表；但逐期实际排名（actual_rank）
    只在原始响应里算过、没有单列存下来，且 EXACT4 的实际组合几乎总在
    Top 72 之外，无法只从落库的 Top N 反推。因此这里用 ModelRun 存下的
    模型名、参数与 train_size，从现存 draws 表确定性地重算同一份榜单，
    并用 run.data_hash 校验训练数据自回放后是否被改过：
    - 校验通过：重算结果与原始榜单一致；
    - 校验失败：在 warning 里明示，原始榜单以 ranking_entries 表为准。
    目标期已不在库里时无法重算，报 ValueError（路由转 422）。
    """
    run = session.get(ModelRun, run_id)
    if run is None:
        raise LookupError("回放记录不存在")
    rows, target_index = _load_training_rows(session, run.game, run.target_issue)
    if target_index is None:
        raise ValueError("目标期数据已不在数据库中，无法复查该次回放")

    target = rows[target_index]
    training_rows = rows[:target_index]
    training = [
        DrawVector(issue=row.issue, draw_date=row.draw_date, digits=row.digits)
        for row in training_rows
    ]
    data_verified = (
        len(training_rows) == run.train_size
        and _data_hash(training) == run.data_hash
    )
    distribution = build_distribution(
        ModelName(run.model_name), training, run.parameters or {}
    )
    # Existing replays only stored 72 entries. Do not present larger tiers
    # than the original run recorded.
    saved_depth = session.scalar(
        select(func.max(RankingEntry.rank)).where(
            RankingEntry.model_run_id == run.id, RankingEntry.mask == "EXACT4"
        )
    ) or 72
    available = [k for k in ALL_K_VALUES if k in DEFAULT_K_VALUES or k <= saved_depth]
    markets: list[dict[str, Any]] = []
    for view in market_views(distribution, target.digits):
        k_values = market_tiers(view.mask, available)
        ranking = top_ranked(view.values, view.labels, max(k_values))
        rank = actual_rank(view.values, view.actual_index)
        actual = actual_candidate(view.mask, target.digits)
        markets.append(_market_payload(view, ranking, rank, actual, k_values))

    warning = (
        "这是开奖已经发生后的历史伪实时回放：模型只读取目标期之前的数据。"
        "结果不能证明未来开奖可被预测。"
    )
    if not data_verified:
        warning += (
            "注意：目标期之前的训练数据自本次回放后发生变化，当前为按现存数据"
            "重新计算的结果；原始榜单以 ranking_entries 表为准。"
        )
    return {
        "run_id": run.id,
        "game": run.game,
        "target_issue": run.target_issue,
        "target_date": target.draw_date,
        "actual_four": target.four,
        "model_name": run.model_name,
        "train_start_issue": run.train_start_issue,
        "train_end_issue": run.train_end_issue,
        "train_size": run.train_size,
        "generated_at": run.generated_at,
        "markets": markets,
        "warning": warning,
        "data_hash_verified": data_verified,
    }
