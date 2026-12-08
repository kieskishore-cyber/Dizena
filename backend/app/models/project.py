"""Projects owned by guest sessions."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow():
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("guest_sessions.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200), default="Untitled project")
    mode: Mapped[int] = mapped_column(Integer, default=0)  # 0–3 matching frontend MODES
    prompt: Mapped[str] = mapped_column(Text, default="")
    # Clarification answers keyed by facet k
    answers: Mapped[dict] = mapped_column(JSONType, default=dict)
    status: Mapped[str] = mapped_column(
        String(40), default="draft", index=True
    )  # draft|processing|completed|partial|needs-clarification|failed
    active_version_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    brief_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    brief_data: Mapped[Optional[dict]] = mapped_column(JSONType, nullable=True)
    limits: Mapped[list] = mapped_column(JSONType, default=list)
    extra: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session = relationship("GuestSession", back_populates="projects")
    analysis = relationship(
        "PromptAnalysis", back_populates="project", uselist=False, cascade="all, delete-orphan"
    )
    references = relationship(
        "Reference", back_populates="project", cascade="all, delete-orphan"
    )
    concepts = relationship(
        "DesignConcept", back_populates="project", cascade="all, delete-orphan"
    )
    versions = relationship(
        "DesignVersion", back_populates="project", cascade="all, delete-orphan"
    )
    jobs = relationship(
        "GenerationJob", back_populates="project", cascade="all, delete-orphan"
    )
