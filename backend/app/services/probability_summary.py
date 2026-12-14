from functools import lru_cache

import numpy as np

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import (
    ENSEMBLE_MIN_TRAIN, Game, MarketMask, ModelName, ProbabilityModel, RunStatus, market_tiers,
)
from app.models import BacktestJob
from app.quant.markets import (
    LABELS,
    actual_rank,
    baseline_probability,
    market_probabilities,
    market_views,
    top_ranked,
)
from app.quant.models import (
    build_distribution, ensemble_mean, walk_forward_components, walk_forward_distributions,
)
from app.quant.types import DrawVector
from app.services.draws import load_draw_vectors


@lru_cache(maxsize=2)
def ensemble_components(draws: tuple[DrawVector, ...]):
    return {model.value: build_distribution(model, draws, {}) for model in ModelName}


def add_component_lists(groups, components):
    markets = {name: market_probabilities(grid) for name, grid in components.items()}
    for group in groups:
        mask = MarketMask(group["mask"])
        labels = LABELS[mask]
        lists = {name: [r.candidate for r in top_ranked(market[mask], labels, max(market_tiers(mask)))]
                 for name, market in markets.items()}
        wanted = {code for codes in lists.values() for code in codes}
        wanted.update(row["candidate"] for row in group["ranking"])
        group["component_lists"] = lists
        group["scores"] = {
            label: {name: float(market[mask][i]) for name, market in markets.items()}
            for i, label in enumerate(labels) if label in wanted
        }


@lru_cache(maxsize=2)
def ensemble_history(draws: tuple[DrawVector, ...]):
    targets = range(max(ENSEMBLE_MIN_TRAIN, len(draws) - 1000), len(draws))
    components = walk_forward_components(draws, targets)
    names = [m.value for m in ModelName] + ["ensemble"]
    masks = list(MarketMask)
    ranks = np.empty((len(targets), len(names), len(masks)), dtype=int)
    for t, (index, grids) in enumerate(zip(targets, components, strict=True)):
        for m, grid in enumerate([*grids, ensemble_mean(grids)]):
            for j, view in enumerate(market_views(grid, draws[index].digits)):
                ranks[t, m, j] = actual_rank(view.values, view.actual_index)
    return {
        mask.value: {k: [
            {"n": n, "hits": dict(zip(names, (ranks[-n:, :, j] <= k).sum(axis=0).tolist()))}
            for n in (5, 10, 50, 100, 500, 1000) if n <= len(targets)
        ] for k in market_tiers(mask)} for j, mask in enumerate(masks)
    }

def summarize_groups(grid) -> list[dict]:
    groups = []
    for mask, values in market_probabilities(grid).items():
        tiers = market_tiers(mask)
        ranking = top_ranked(values, LABELS[mask], max(tiers))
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
                for k in tiers
            ],
        })
    return groups


def model_recommendations(session: Session, game: Game) -> dict:
    return rank_models(tuple(load_draw_vectors(session, game)))


@lru_cache(maxsize=4)
def rank_models(draws: tuple[DrawVector, ...]) -> dict:
    min_training = 100
    min_targets = 100
    targets = min(500, len(draws) - min_training)
    if targets < min_targets:
        return {"targets": 0, "min_draws": min_training + min_targets, "rankings": {}}

    tiers = {mask: market_tiers(mask) for mask in MarketMask}
    rankings = {mask.value: {k: [] for k in tiers[mask]} for mask in MarketMask}
    indices = range(len(draws) - targets, len(draws))
    for model in ModelName:
        hits = {mask: [0] * len(tiers[mask]) for mask in MarketMask}
        distributions = walk_forward_distributions(model, draws, indices, {})
        for index, grid in zip(indices, distributions, strict=True):
            for view in market_views(grid, draws[index].digits):
                rank = actual_rank(view.values, view.actual_index)
                for column, k in enumerate(tiers[view.mask]):
                    hits[view.mask][column] += int(rank <= k)
        for mask, counts in hits.items():
            for k, count in zip(tiers[mask], counts, strict=True):
                rankings[mask.value][k].append({"model": model.value, "hits": count})

    for group_sizes in rankings.values():
        for models in group_sizes.values():
            models.sort(key=lambda model: model["hits"], reverse=True)

    return {
        "targets": targets,
        "start": draws[indices.start].draw_date.isoformat(),
        "end": draws[-1].draw_date.isoformat(),
        "rankings": rankings,
    }


def estimate_distribution(session: Session, game: Game, model: ProbabilityModel):
    draws = load_draw_vectors(session, game)
    if not draws:
        raise HTTPException(409, "请先同步或导入已开奖数据。")
    audit = session.scalar(
        select(BacktestJob)
        .where(
            BacktestJob.game == game.value, BacktestJob.model_name == str(model),
            BacktestJob.status == RunStatus.SUCCEEDED.value,
        )
        .order_by(BacktestJob.finished_at.desc(), BacktestJob.id.desc())
        .limit(1)
    )
    if model == "ensemble":
        if len(draws) < ENSEMBLE_MIN_TRAIN:
            raise HTTPException(409, "综合模型需要至少 100 期历史开奖。")
        components = ensemble_components(tuple(draws))
        return draws, audit, {}, ensemble_mean(list(components.values()))
    params = audit.parameters if audit else {}
    min_train = audit.min_train_size if audit else 100
    if model != ModelName.UNIFORM and len(draws) < min_train:
        raise HTTPException(409, f"这个模型需要至少 {min_train} 期历史数据，目前只有 {len(draws)} 期。")
    return draws, audit, params, build_distribution(model, draws, params)


def summarize_probability(session: Session, game: Game, model: ProbabilityModel) -> dict:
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
    groups = summarize_groups(grid)
    history = None
    if model == "ensemble":
        snapshot = tuple(draws)
        add_component_lists(groups, ensemble_components(snapshot))
        history = ensemble_history(snapshot)
        conclusion = "四种模型使用默认参数各算一次，每种占 25%。按同一组码的平均概率重新排名。"
    return {
        "game": game.value,
        "model": str(model),
        "last_issue": draws[-1].issue,
        "last_draw_date": draws[-1].draw_date.isoformat(),
        "draw_count": len(draws),
        "parameters": params,
        "positions": next_rows,
        "fair_position_probability": 0.1,
        "fair_exact_probability": 0.0001,
        "conclusion": conclusion,
        "groups": groups,
        "ensemble_history": history,
        "audit": None if not audit_summary else {
            "job_id": str(audit.id),
            "targets": audit_summary.get("evaluated_targets"),
            "start": audit_summary.get("target_start"),
            "end": audit_summary.get("target_end"),
            "k": k,
            "metrics": [row for row in metrics if row["k"] == k],
        },
    }
