from fastapi import APIRouter

from app.api.deps import DbSession
from app.services.draws import dashboard_overview

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview")
def overview(session: DbSession) -> dict:
    return dashboard_overview(session)
