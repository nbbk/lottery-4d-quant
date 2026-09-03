from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import DEFAULT_K_VALUES, Game, ModelName
from app.models import Draw, ModelRun, RankingEntry
from app.quant.markets import actual_candidate, actual_rank, market_views, top_ranked
from app.quant.models import build_distribution
from app.quant.types import DrawVector


def _data_hash(draws: Sequence[DrawVector]) -> str:
    payload = [[draw.issue, draw.draw_date.isoformat(), *draw.digits] for draw in draws]
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def run_historical_replay(
    session: Session,
    *,
    game: Game,
    target_issue: str,
    model_name: str,
    parameters: dict[str, Any] | None = None,
    min_train_size: int = 100,
    k_values: Sequence[int] = DEFAULT_K_VALUES,
) -> dict[str, Any]:
    name = ModelName(model_name)
    rows = list(
        session.scalars(
            select(Draw)
            .where(Draw.game == game.value)
            .order_by(Draw.draw_date.asc(), Draw.issue.asc(), Draw.id.asc())
        )
    )
    target_index = next((i for i, row in enumerate(rows) if row.issue == target_issue), None)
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
    max_k = max(normalized_k)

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
        ranking = top_ranked(view.values, view.labels, max_k)
        rank = actual_rank(view.values, view.actual_index)
        actual = actual_candidate(view.mask, target.digits)
        cumulative = np.cumsum([item.probability for item in ranking])
        baseline_by_k: dict[str, float] = {}
        hit_by_k: dict[str, bool] = {}
        selected_mass_by_k: dict[str, float] = {}
        for k in normalized_k:
            effective_k = min(k, view.candidate_space)
            baseline_by_k[str(k)] = effective_k / view.candidate_space
            hit_by_k[str(k)] = rank <= effective_k
            selected_mass_by_k[str(k)] = float(cumulative[effective_k - 1])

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
            {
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
