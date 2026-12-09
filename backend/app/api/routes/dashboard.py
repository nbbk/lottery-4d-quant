from fastapi import APIRouter

from app.api.deps import DbSession
from app.core.config import settings
from app.services.draws import dashboard_overview

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview")
def overview(session: DbSession) -> dict:
    overview = dashboard_overview(session)
    if settings.demo_mode:
        overview["research_notice"] = "当前使用独立的合成示例数据，可试跑回测和历史回放。"
    return overview
