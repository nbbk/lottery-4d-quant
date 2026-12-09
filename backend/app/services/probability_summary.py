from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import DEFAULT_K_VALUES, Game, ModelName, RunStatus
from app.models import BacktestJob
from app.quant.markets import LABELS, baseline_probability, market_probabilities, top_ranked
from app.quant.models import build_distribution
from app.services.draws import load_draw_vectors


def summarize_groups(grid) -> list[dict]:
    groups = []
    for mask, values in market_probabilities(grid).items():
        ranking = top_ranked(values, LABELS[mask], max(DEFAULT_K_VALUES))
        groups.append({
            "mask": mask.value,
            "ranking": [
                {"rank": row.rank, "candidate": row.candidate, "probability": row.probability}
                for row in ranking
            ],
            "levels": [
                {
                    "k": k,
                    "model_mass": sum(row.probability for row in ranking[:k]),
                    "baseline": baseline_probability(mask, k),
                }
                for k in DEFAULT_K_VALUES
            ],
        })
    return groups


def estimate_distribution(session: Session, game: Game, model: ModelName):
    draws = load_draw_vectors(session, game)
    if not draws:
        raise HTTPException(409, "请先同步或导入已开奖数据。")
    audit = session.scalar(
        select(BacktestJob)
        .where(
            BacktestJob.game == game.value, BacktestJob.model_name == model.value,
            BacktestJob.status == RunStatus.SUCCEEDED.value,
        )
        .order_by(BacktestJob.finished_at.desc(), BacktestJob.id.desc())
        .limit(1)
    )
    params = audit.parameters if audit else {}
    min_train = audit.min_train_size if audit else 100
    if model != ModelName.UNIFORM and len(draws) < min_train:
        raise HTTPException(409, f"这个模型需要至少 {min_train} 期历史数据，目前只有 {len(draws)} 期。")
    return draws, audit, params, build_distribution(model, draws, params)


def summarize_probability(session: Session, game: Game, model: ModelName) -> dict:
    draws, audit, params, grid = estimate_distribution(session, game, model)
    audit_summary = audit.summary if audit else None
    metrics = audit_summary.get("metrics", []) if audit_summary else []
    k_values = sorted({row["k"] for row in metrics})
    k = 9 if 9 in k_values else (k_values[0] if k_values else None)
    marginals = [
        grid.sum(axis=tuple(axis for axis in range(4) if axis != position))
        for position in range(4)
    ]
    next_rows = []
    for digit in range(10):
        row = {"digit": digit}
        for position, probabilities in enumerate(marginals, start=1):
            row[f"p{position}"] = float(probabilities[digit])
        next_rows.append(row)

    if not audit_summary:
        conclusion = "这个彩种和模型还没有已完成的样本外回测。目前只能看到模型估计，可靠性未验证。"
    else:
        conclusion = audit_summary["conclusion"]
    return {
        "game": game.value,
        "model": model.value,
        "last_issue": draws[-1].issue,
        "last_draw_date": draws[-1].draw_date.isoformat(),
        "draw_count": len(draws),
        "parameters": params,
        "positions": next_rows,
        "fair_position_probability": 0.1,
        "fair_exact_probability": 0.0001,
        "conclusion": conclusion,
        "groups": summarize_groups(grid),
        "audit": None if not audit_summary else {
            "job_id": str(audit.id),
            "targets": audit_summary.get("evaluated_targets"),
            "start": audit_summary.get("target_start"),
            "end": audit_summary.get("target_end"),
            "k": k,
            "metrics": [row for row in metrics if row["k"] == k],
        },
    }
