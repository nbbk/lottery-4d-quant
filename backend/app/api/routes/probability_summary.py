import csv
from io import StringIO

from fastapi import APIRouter, Response

from app.api.deps import DbSession
from app.core.enums import Game, ModelName
from app.services.probability_summary import (
    ProbabilityModel,
    add_component_lists,
    ensemble_components,
    estimate_distribution,
    model_recommendations,
    summarize_groups,
    summarize_probability,
)

router = APIRouter(prefix="/research", tags=["research"])


@router.get("/probability-summary")
def probability_summary(session: DbSession, game: Game, model: ProbabilityModel):
    return summarize_probability(session, game, model)


@router.get("/model-recommendations")
def recommendation_summary(session: DbSession, game: Game):
    return model_recommendations(session, game)


@router.get("/probability-data.csv")
def probability_csv(session: DbSession, game: Game, model: ProbabilityModel):
    draws, _, _, grid = estimate_distribution(session, game, model)
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("last_draw_date", "last_issue", "candidate", "model_probability", "fair_probability"))
    for index, probability in enumerate(grid.ravel()):
        writer.writerow((draws[-1].draw_date, draws[-1].issue, f"{index:04d}", f"{probability:.12f}", "0.0001"))
    return Response(
        buffer.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{game.value}-{model}-probabilities.csv"'},
    )


@router.get("/probability-groups.csv")
def probability_groups_csv(session: DbSession, game: Game, model: ProbabilityModel):
    draws, _, _, grid = estimate_distribution(session, game, model)
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    groups = summarize_groups(grid)
    columns = [m.value for m in ModelName] if model == "ensemble" else []
    if columns:
        add_component_lists(groups, ensemble_components(tuple(draws)))
    writer.writerow(("last_draw_date", "last_issue", "mask", "top_k", "rank", "candidate",
                     "model_probability", "model_mass", "fair_baseline", *columns))
    for group in groups:
        for level in group["levels"]:
            for candidate in group["ranking"][:level["k"]]:
                writer.writerow((
                    draws[-1].draw_date, draws[-1].issue, group["mask"], level["k"],
                    candidate["rank"], candidate["candidate"], f'{candidate["probability"]:.12f}',
                    f'{level["model_mass"]:.12f}', f'{level["baseline"]:.12f}',
                    *(group["scores"][candidate["candidate"]][m] for m in columns),
                ))
    return Response(
        buffer.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{game.value}-{model}-groups.csv"'},
    )
