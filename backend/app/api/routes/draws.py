import csv

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import DbSession, require_admin
from app.core.config import settings
from app.core.enums import Game
from app.models import Draw
from app.schemas.common import DrawList, DrawOut
from app.services.draw_csv import MAX_CSV_BYTES, export_draws, import_draws
from app.services.draws import list_draws, position_frequencies

router = APIRouter(prefix="/draws", tags=["draws"])


@router.get("/export.csv")
def export_csv(session: DbSession, game: Game) -> Response:
    return Response(
        export_draws(session, game), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{game.value}-draws.csv"'},
    )


@router.post("/import.csv", dependencies=[Depends(require_admin)])
def import_csv(session: DbSession, file: UploadFile) -> dict[str, int]:
    if settings.demo_mode:
        raise HTTPException(409, "请在正式模式中导入历史数据。")
    try:
        return import_draws(session, file.file.read(MAX_CSV_BYTES + 1))
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "CSV 必须使用 UTF-8 编码。") from exc
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc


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
