"""Analysis, clarification, and brief schemas (frontend-compatible)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import APIModel


class FacetOut(APIModel):
    k: str
    l: str
    st: str  # Confirmed | Unclear | Missing
    ev: str = ""
    q: str = ""
    o: List[str] = Field(default_factory=list)


class QuestionOut(APIModel):
    k: str
    l: str
    q: str
    o: List[str] = Field(default_factory=list)
    st: Optional[str] = None
    optional: bool = False


class AnalysisOut(APIModel):
    project_id: str
    facets: List[FacetOut]
    questions: List[QuestionOut]
    conflicts: List[str]
    assumptions: List[str]
    status: str = "completed"  # completed | needs-clarification | failed
    model: Optional[str] = None
    provider: Optional[str] = None


class AnalyseRequest(BaseModel):
    """Optional body; uses stored project.prompt by default."""
    prompt: Optional[str] = Field(default=None, max_length=20000)


class ClarificationAnswersIn(BaseModel):
    answers: Dict[str, str] = Field(default_factory=dict)
    # Merge with existing answers when True (default); replace when False
    merge: bool = True


class ClarificationOut(APIModel):
    project_id: str
    answers: Dict[str, str]
    questions: List[QuestionOut]
    open_count: int


class BriefOut(APIModel):
    project_id: str
    brief: Dict[str, Any]
    brief_text: str
    conflicts: List[str]
    assumptions: List[str]
