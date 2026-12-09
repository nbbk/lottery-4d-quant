from fastapi import APIRouter, Depends

from app.api.routes import backtests, collectors, dashboard, draws, health, preferences, probability_summary, research
from app.api.deps import require_application_login

api_router = APIRouter(dependencies=[Depends(require_application_login)])
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(draws.router)
api_router.include_router(collectors.router)
api_router.include_router(research.router)
api_router.include_router(probability_summary.router)
api_router.include_router(backtests.router)
api_router.include_router(preferences.router)
