"""Version and refinement schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import APIModel
from app.schemas.design import DesignDocument


class VersionOut(APIModel):
    id: str
    project_id: str
    version_number: int
    label: str
    concept_id: Optional[str] = None
    concept_name: Optional[str] = None
    is_current: bool
    created_at: datetime
    design_document: Optional[DesignDocument] = None


class VersionSummaryOut(APIModel):
    id: str
    project_id: str
    version_number: int
    label: str
    concept_name: Optional[str] = None
    is_current: bool
    created_at: datetime


class VersionListOut(APIModel):
    versions: List[VersionSummaryOut]
    total: int
    active_version_id: Optional[str] = None


class VersionCreateIn(BaseModel):
    design_document: Dict[str, Any]
    label: str = "Manual save"
    set_active: bool = True


class DesignUpdateIn(BaseModel):
    design_document: Dict[str, Any]
    create_new_version: bool = False
    label: Optional[str] = None


class RefinementIn(BaseModel):
    instruction: str = Field(..., min_length=3, max_length=4000)
    version_id: Optional[str] = None  # defaults to active


class RefinementProposalOut(APIModel):
    id: str
    project_id: str
    base_version_id: str
    instruction: str
    summary: str
    notes: List[str] = Field(default_factory=list)
    design_document: DesignDocument
    status: str
    created_at: str
    model: Optional[str] = None
    provider: Optional[str] = None


class RefinementApplyOut(APIModel):
    proposal_id: str
    status: str
    version: VersionOut
