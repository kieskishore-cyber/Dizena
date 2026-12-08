"""DIZENA FastAPI application — Phase 8: export, security, production readiness."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.ai.factory import provider_status
from app.api.routes import (
    analysis,
    design_studio,
    exports,
    generation,
    health,
    projects,
    references,
    sessions,
)
from app.core.config import get_settings
from app.core.database import get_engine_status, init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("dizena")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await init_db()
    logger.info(
        "DIZENA Phase 8 starting · env=%s · db=%s · ai=%s",
        settings.app_env,
        get_engine_status(),
        provider_status(),
    )
    if settings.is_production and settings.secret_key.startswith("dev-only"):
        logger.warning("SECRET_KEY still looks like a development default")
    yield
    logger.info("DIZENA shutting down")


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title="DIZENA API",
        description=(
            "Backend for DIZENA — The Infinite Atelier. "
            "Phase 8: HTML/ZIP export, security hardening, production readiness."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    application.include_router(health.router, prefix="/api")
    application.include_router(sessions.router, prefix="/api")
    application.include_router(projects.router, prefix="/api")
    application.include_router(analysis.router, prefix="/api")
    application.include_router(generation.router, prefix="/api")
    application.include_router(references.router, prefix="/api")
    application.include_router(design_studio.router, prefix="/api")
    application.include_router(exports.router, prefix="/api")

    @application.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        # Log full traceback server-side; never leak secrets to clients
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-DIZENA-Phase", "8")
        return response

    @application.get("/", tags=["meta"])
    async def root():
        return {
            "service": settings.app_name,
            "version": __version__,
            "phase": 8,
            "docs": "/docs" if not settings.is_production else None,
            "health": "/api/health",
            "ai": provider_status(),
        }

    return application


app = create_app()
