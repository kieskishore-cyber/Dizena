"""Reference and research schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, HttpUrl

from app.schemas.common import APIModel


class ReferenceOut(APIModel):
    id: str
    project_id: str
    ref_type: str
    name: str
    original_url: Optional[str] = None
    filename: Optional[str] = None
    mime_type: Optional[str] = None
    file_size: Optional[int] = None
    detail: str = ""
    inspection: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ReferenceListOut(APIModel):
    references: List[ReferenceOut]
    total: int


class UrlReferenceIn(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)


class SampleReferenceIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=500)
    detail: str = Field(default="", max_length=2000)
    colours: List[str] = Field(default_factory=list, max_length=8)
    patterns: List[str] = Field(default_factory=list, max_length=8)


class ResearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    limit: int = Field(default=5, ge=1, le=10)


class ResearchOut(APIModel):
    query: str
    provider: Optional[str]
    observations: List[Dict[str, Any]]
    interpretations: List[Any]
    recommendations: List[Any]
    sources: List[str]
    note: str
