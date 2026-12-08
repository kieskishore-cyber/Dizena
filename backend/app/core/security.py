"""Guest session cookies + DB-backed ownership helpers."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import Cookie, Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db

settings = get_settings()


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret_key, salt="dizena-guest-session-v1")


def create_session_token(session_id: str) -> str:
    return _serializer().dumps({"sid": session_id})


def read_session_token(token: str) -> Optional[str]:
    try:
        data = _serializer().loads(token, max_age=settings.session_max_age_seconds)
        sid = data.get("sid")
        return sid if isinstance(sid, str) else None
    except (BadSignature, SignatureExpired, TypeError, KeyError):
        return None


def new_session_id() -> str:
    return str(uuid.uuid4())


def cookie_kwargs(token: str) -> dict:
    return {
        "key": settings.session_cookie_name,
        "value": token,
        "httponly": True,
        "samesite": "lax",
        "max_age": settings.session_max_age_seconds,
        "secure": settings.is_production,
        "path": "/",
    }


async def get_or_create_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Resolve guest session from HTTP-only cookie; create if missing."""
    from app.models.session import GuestSession

    cookie = request.cookies.get(settings.session_cookie_name)
    sid = read_session_token(cookie) if cookie else None

    if sid:
        result = await db.execute(select(GuestSession).where(GuestSession.id == sid))
        session = result.scalar_one_or_none()
        if session:
            session.last_seen_at = datetime.now(timezone.utc)
            return session

    sid = new_session_id()
    session = GuestSession(id=sid)
    db.add(session)
    await db.flush()

    response.set_cookie(**cookie_kwargs(create_session_token(sid)))
    return session


async def require_project_owner(
    project_id: str,
    session=Depends(get_or_create_session),
    db: AsyncSession = Depends(get_db),
):
    from app.models.project import Project

    result = await db.execute(select(Project).where(Project.id == str(project_id)))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.session_id != session.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Not your project")
    return project
