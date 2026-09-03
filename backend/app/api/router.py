from fastapi import APIRouter

from app.api.routes import backtests, collectors, dashboard, draws, health, research

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(draws.router)
api_router.include_router(collectors.router)
api_router.include_router(research.router)
api_router.include_router(backtests.router)
