"""Async SQLAlchemy 2 engine and session management."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Optional

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings

engine: Optional[AsyncEngine] = None
AsyncSessionLocal: Optional[async_sessionmaker[AsyncSession]] = None


class Base(DeclarativeBase):
    pass


def _build_engine() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    settings = get_settings()
    connect_args: dict = {}
    engine_kwargs: dict = {"pool_pre_ping": True}

    if settings.is_sqlite:
        connect_args = {"check_same_thread": False}
        # Always StaticPool for SQLite so the same connection is reused across
        # the app (required for :memory: and avoids cross-loop pool issues).
        engine_kwargs = {
            "poolclass": StaticPool,
            "connect_args": connect_args,
        }
        eng = create_async_engine(settings.database_url, echo=False, **engine_kwargs)
    else:
        eng = create_async_engine(
            settings.database_url,
            echo=bool(settings.debug),
            pool_pre_ping=True,
        )

    session_factory = async_sessionmaker(
        eng,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return eng, session_factory


def configure_engine() -> None:
    global engine, AsyncSessionLocal
    engine, AsyncSessionLocal = _build_engine()


# Eager init for normal process start
configure_engine()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if AsyncSessionLocal is None:
        configure_engine()
    assert AsyncSessionLocal is not None
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Create tables. Recreates engine so tests bind to the current event loop."""
    global engine, AsyncSessionLocal
    import app.models  # noqa: F401

    if engine is not None:
        await engine.dispose()
    configure_engine()
    assert engine is not None
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def get_engine_status() -> str:
    settings = get_settings()
    if settings.is_sqlite:
        return "sqlite"
    return "postgresql"


def database_configured() -> bool:
    return bool(get_settings().database_url.strip())
