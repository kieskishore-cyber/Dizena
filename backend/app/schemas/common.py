"""Shared response schemas."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthOut(APIModel):
    status: str = "ok"
    version: str
    app: str
    environment: str
    database: str
    sessions: str = "guest_database"


class SessionOut(APIModel):
    session_id: str
    created_at: str
    last_seen_at: str
    is_new: bool = False
    account_linked: bool = False


class MessageOut(APIModel):
    message: str
    detail: Optional[str] = None


class ErrorOut(APIModel):
    detail: Any
