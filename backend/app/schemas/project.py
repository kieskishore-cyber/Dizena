"""Project request/response schemas aligned with frontend P / localStorage."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import APIModel


class ProjectCreate(BaseModel):
    mode: int = Field(ge=0, le=3, default=0)
    prompt: str = Field(default="", max_length=20000)
    name: Optional[str] = Field(default=None, max_length=200)
    answers: Dict[str, str] = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    prompt: Optional[str] = Field(default=None, max_length=20000)
    answers: Optional[Dict[str, str]] = None
    status: Optional[str] = Field(default=None, max_length=40)
    brief_text: Optional[str] = None
    active_version_id: Optional[str] = None
    mode: Optional[int] = Field(default=None, ge=0, le=3)


class ProjectOut(APIModel):
    id: str
    name: str
    mode: int
    prompt: str
    answers: Dict[str, Any]
    status: str
    active_version_id: Optional[str]
    brief_text: Optional[str]
    brief_data: Optional[Dict[str, Any]]
    limits: List[Any]
    created_at: datetime
    updated_at: datetime


class ProjectListOut(APIModel):
    projects: List[ProjectOut]
    total: int


class MigrateRequest(BaseModel):
    """Import browser localStorage project into the current guest session.

    The client must keep dizena:project:v1 / dizena:studio:v1 until this
    endpoint returns success. Server never instructs the client to delete
    local data; that remains a client decision after confirmation.
    """

    local_project: Dict[str, Any]
    local_studio: Optional[Dict[str, Any]] = None


class MigrateResponse(APIModel):
    project: ProjectOut
    versions_imported: int
    message: str
