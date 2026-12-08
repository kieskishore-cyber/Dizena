"""Anonymous guest session endpoints (DB-backed)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    cookie_kwargs,
    create_session_token,
    new_session_id,
    read_session_token,
)
from app.models.session import GuestSession
from app.schemas.common import SessionOut

router = APIRouter(tags=["session"])
settings = get_settings()


def _iso(dt) -> str:
    if dt is None:
        return ""
    return dt.isoformat()


@router.get("/session", response_model=SessionOut)
async def get_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    cookie = request.cookies.get(settings.session_cookie_name)
    sid = read_session_token(cookie) if cookie else None
    is_new = False
    session = None
    if sid:
        result = await db.execute(select(GuestSession).where(GuestSession.id == sid))
        session = result.scalar_one_or_none()
        if session:
            session.last_seen_at = datetime.now(timezone.utc)

    if session is None:
        sid = new_session_id()
        session = GuestSession(id=sid)
        db.add(session)
        await db.flush()
        response.set_cookie(**cookie_kwargs(create_session_token(sid)))
        is_new = True

    return SessionOut(
        session_id=session.id,
        created_at=_iso(session.created_at),
        last_seen_at=_iso(session.last_seen_at),
        is_new=is_new,
        account_linked=session.user_id is not None,
    )


@router.post("/session", response_model=SessionOut)
async def create_session(
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    sid = new_session_id()
    session = GuestSession(id=sid)
    db.add(session)
    await db.flush()
    response.set_cookie(**cookie_kwargs(create_session_token(sid)))
    return SessionOut(
        session_id=session.id,
        created_at=_iso(session.created_at),
        last_seen_at=_iso(session.last_seen_at),
        is_new=True,
        account_linked=False,
    )
