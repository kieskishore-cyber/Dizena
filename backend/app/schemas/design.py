"""Design Studio document contract — verified against DIZENA frontend."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator


class GeomBox(BaseModel):
    x: float = 0
    y: float = 0
    w: float = 100
    h: float = 24
    hid: Optional[int] = None


class ResponsiveGeom(BaseModel):
    desktop: GeomBox
    tablet: GeomBox
    mobile: GeomBox


class SizeScale(BaseModel):
    desktop: float
    tablet: float
    mobile: float


class ElementStyle(BaseModel):
    model_config = {"extra": "allow"}

    f: Optional[str] = None  # font family
    w: Optional[Union[int, float]] = None  # weight
    c: Optional[str] = None  # colour
    a: Optional[str] = None  # align
    ls: Optional[Union[float, str]] = None
    lh: Optional[float] = None
    tt: Optional[str] = None
    bg: Optional[str] = None
    bg2: Optional[str] = None
    grad: Optional[Union[int, bool]] = None
    ang: Optional[float] = None
    bc: Optional[str] = None
    bw: Optional[float] = None
    radius: Optional[float] = None
    o: Optional[float] = None
    fit: Optional[str] = None


class DesignElement(BaseModel):
    id: str
    r: str  # role key used by GEOM / COL
    type: str  # text | button | shape | image
    name: str
    text: str = ""
    href: str = ""
    src: str = ""
    sz: Optional[SizeScale] = None
    st: Dict[str, Any] = Field(default_factory=dict)
    g: ResponsiveGeom
    hidden: Optional[bool] = None

    @field_validator("type")
    @classmethod
    def type_ok(cls, v: str) -> str:
        allowed = {"text", "button", "shape", "image"}
        if v not in allowed:
            raise ValueError(f"type must be one of {allowed}")
        return v


class DesignGroup(BaseModel):
    id: str
    name: str
    kids: List[DesignElement] = Field(default_factory=list)
    hidden: Optional[bool] = None


class DesignDocument(BaseModel):
    """Root Studio document: v, name, bg, pal, groups."""

    v: int = 1
    name: str
    bg: str
    pal: List[str] = Field(min_length=2, max_length=8)
    groups: List[DesignGroup] = Field(min_length=1)

    @field_validator("pal")
    @classmethod
    def pal_hex(cls, v: List[str]) -> List[str]:
        out = []
        for c in v:
            s = str(c).strip()
            if not s.startswith("#"):
                s = "#" + s
            out.append(s)
        return out


class ConceptOut(BaseModel):
    id: str
    name: str
    role: str = ""
    layout_key: str = "clean"
    layout_desc: str = ""
    type_desc: str = ""
    palette: List[str] = Field(default_factory=list)
    rationale: str = ""
    head: str = ""
    secs: List[str] = Field(default_factory=list)
    cta: str = "Get started"
    score: int = 0


class ConceptsOut(BaseModel):
    project_id: str
    concepts: List[ConceptOut]


class GenerateWebsiteIn(BaseModel):
    concept_id: Optional[str] = None
    concept_index: Optional[int] = None


class GenerateWebsiteOut(BaseModel):
    project_id: str
    version_id: str
    concept: Optional[ConceptOut] = None
    design_document: DesignDocument
    label: str
    image_generation_status: str = "not_attempted"
    image_generation_count: int = 0
    image_generation_total: int = 0


class WorkflowOut(BaseModel):
    project_id: str
    mode: int
    status: str
    analysis: Optional[Dict[str, Any]] = None
    concepts: Optional[List[ConceptOut]] = None
    brief_text: Optional[str] = None
    version_id: Optional[str] = None
    design_document: Optional[DesignDocument] = None
    image_generation_status: str = "not_attempted"
    image_generation_count: int = 0
    image_generation_total: int = 0
    limits: List[str] = Field(default_factory=list)
    message: str = ""
