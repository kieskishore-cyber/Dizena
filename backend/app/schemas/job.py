"""Generation job schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import APIModel


class JourneyStepOut(APIModel):
    step_id: str
    label: str
    status: str
    detail: str
    ord: int
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class GenerationJobOut(APIModel):
    id: str
    project_id: str
    status: str
    progress: int
    current_stage: Optional[str]
    error: Optional[str]
    result_summary: Dict[str, Any]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
    steps: List[JourneyStepOut] = Field(default_factory=list)


class GenerationCreateOut(APIModel):
    job: GenerationJobOut
    message: str


class JobListOut(APIModel):
    jobs: List[GenerationJobOut]
    total: int
