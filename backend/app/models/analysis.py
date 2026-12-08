"""Prompt analysis results."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow():
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class PromptAnalysis(Base):
    __tablename__ = "prompt_analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True
    )
    # Facets: [{k, l, st, ev, q, o}, ...]
    facets: Mapped[list] = mapped_column(JSONType, default=list)
    questions: Mapped[list] = mapped_column(JSONType, default=list)
    conflicts: Mapped[list] = mapped_column(JSONType, default=list)
    assumptions: Mapped[list] = mapped_column(JSONType, default=list)
    raw_ai: Mapped[Optional[dict]] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    project = relationship("Project", back_populates="analysis")
