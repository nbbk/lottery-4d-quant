from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import DbSession
from app.core.enums import Game
from app.models import Draw
from app.schemas.common import DrawList, DrawOut
from app.services.draws import list_draws, position_frequencies

router = APIRouter(prefix="/draws", tags=["draws"])


@router.get("", response_model=DrawList)
def get_draws(
    session: DbSession,
    game: Game,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    issue: str | None = Query(default=None, max_length=32),
) -> DrawList:
    rows, total = list_draws(
        session, game=game, page=page, page_size=page_size, issue=issue
    )
    return DrawList(
        items=[DrawOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/issues")
def get_draw_issues(
    session: DbSession,
    game: Game,
    limit: int = Query(default=2000, ge=1, le=10000),
) -> list[dict[str, str]]:
    rows = list(
        session.execute(
            select(Draw.issue, Draw.draw_date)
            .where(Draw.game == game.value)
            .order_by(Draw.draw_date.desc(), Draw.issue.desc())
            .limit(limit)
        )
    )
    return [
        {"issue": issue, "draw_date": draw_date.isoformat()}
        for issue, draw_date in rows
    ]


@router.get("/frequencies")
def get_position_frequencies(session: DbSession, game: Game) -> dict:
    return {"game": game.value, "positions": position_frequencies(session, game)}
