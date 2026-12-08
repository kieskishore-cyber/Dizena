"""Health check route."""
from __future__ import annotations

from fastapi import APIRouter

from app import __version__
from app.ai.factory import provider_status
from app.core.config import get_settings
from app.core.database import get_engine_status
from app.schemas.common import HealthOut

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    settings = get_settings()
    ai = provider_status()
    return HealthOut(
        status="ok",
        version=__version__,
        app=settings.app_name,
        environment=settings.app_env,
        database=get_engine_status(),
        sessions="guest_database",
    )
