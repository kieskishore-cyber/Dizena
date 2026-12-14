"""Generate three distinct design concepts from prompt + analysis context."""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIMessage, AIRequest
from app.ai.errors import AIConfigError, AIError
from app.ai.factory import get_ai_provider, provider_status
from app.models.concept import DesignConcept
from app.models.project import Project

logger = logging.getLogger("dizena.concepts")

CONCEPT_SYSTEM = """You are DIZENA's design direction designer.
Given a website/app prompt (and optional analysis/answers/reference notes),
propose EXACTLY 3 genuinely different design concepts.

Return STRICT JSON:
{
  "concepts": [
    {
      "name": "short distinctive name",
      "role": "Closest match | Alternate | Contrast study",
      "layout_key": "editorial|console|market|split|luxe|pop|clean",
      "layout_desc": "one-line layout description",
      "type_desc": "typography direction",
      "palette": ["#bg","#text","#accent","#secondary"],
      "head": "hero headline (max 8 words, derived from the prompt)",
      "secs": ["Section1","Section2","Section3"],
      "section_copy": ["Specific concise paragraph for section 1", "Specific concise paragraph for section 2", "Specific concise paragraph for section 3"],
      "image_directions": ["Specific visual subject for section 1", "Specific visual subject for section 2", "Specific visual subject for section 3"],
      "cta": "button label",
      "rationale": "why this direction fits the prompt (cite prompt words)"
    }
  ]
}

Rules:
- Concepts must differ in layout_key AND palette AND rationale.
- Headlines, section titles, and section_copy must be relevant to the user prompt — never use placeholder text such as "Describe this section".
- section_copy must contain exactly 3 concise, natural website paragraphs (roughly 12–28 words each), describing only what is supported by the prompt. Do not invent features, claims, metrics, awards, customers, or guarantees.
- image_directions must contain exactly 3 distinct, concrete visual-scene descriptions that fit their matching sections. Avoid text, logos, UI screenshots, collages, and generic stock-photo descriptions.
- Palette colours are hex strings.
- Do not invent product features absent from the prompt; sections may be reasonable IA for the stated product type.
"""


def _hex_ok(c: str) -> bool:
    return bool(re.match(r"^#?[0-9A-Fa-f]{3}([0-9A-Fa-f]{3})?([0-9A-Fa-f]{2})?$", c or ""))


def _norm_pal(pal: List[str]) -> List[str]:
    out = []
    for c in pal[:4]:
        s = str(c).strip()
        if not s.startswith("#"):
            s = "#" + s
        if _hex_ok(s):
            out.append(s.upper() if len(s) <= 7 else s)
    defaults = ["#08090D", "#F0EEE8", "#5147FF", "#B76BFF"]
    while len(out) < 4:
        out.append(defaults[len(out)])
    return out[:4]


def _layout_key(v: str) -> str:
    k = (v or "clean").lower().strip()
    allowed = {"editorial", "console", "market", "split", "luxe", "pop", "clean"}
    return k if k in allowed else "clean"


async def generate_concepts(
    db: AsyncSession,
    project: Project,
    *,
    analysis_facets: Optional[List[Dict[str, Any]]] = None,
    reference_notes: Optional[str] = None,
    count: int = 3,
) -> List[DesignConcept]:
    if not provider_status()["configured"]:
        raise AIConfigError(
            "No AI provider is configured. Set AI_PROVIDER, AI_MODEL, and AI_API_KEY "
            "before generating design concepts."
        )

    provider = get_ai_provider()
    facets_txt = json.dumps(analysis_facets or [], ensure_ascii=False)[:3000]
    user = (
        f"Prompt:\n{project.prompt}\n\n"
        f"Answers:\n{json.dumps(project.answers or {}, ensure_ascii=False)}\n\n"
        f"Analysis facets:\n{facets_txt}\n\n"
        f"Reference notes:\n{reference_notes or 'None'}\n\n"
        f"Mode: {project.mode}\n"
        f"Produce {count} concepts."
    )
    resp = await provider.complete(
        AIRequest(
            messages=[
                AIMessage(role="system", content=CONCEPT_SYSTEM),
                AIMessage(role="user", content=user),
            ],
            response_format={"type": "json_object"},
            temperature=0.7,
        )
    )
    try:
        data = json.loads(resp.content)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", resp.content)
        if not m:
            raise AIError("Concept response was not valid JSON", code="ai_parse")
        data = json.loads(m.group(0))

    raw = data.get("concepts") or []
    if not isinstance(raw, list) or not raw:
        raise AIError("Provider returned no concepts", code="ai_empty")

    # Clear previous concepts for this project (replace set)
    existing = await db.execute(
        select(DesignConcept).where(DesignConcept.project_id == project.id)
    )
    for old in existing.scalars().all():
        await db.delete(old)
    await db.flush()

    saved: List[DesignConcept] = []
    roles = ["Closest match", "Alternate", "Contrast study"]
    for i, c in enumerate(raw[:count]):
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or f"Concept {i+1}")[:200]
        row = DesignConcept(
            id=str(uuid.uuid4()),
            project_id=project.id,
            name=name,
            role=str(c.get("role") or roles[min(i, 2)])[:100],
            layout_key=_layout_key(str(c.get("layout_key") or c.get("l") or "clean")),
            layout_desc=str(c.get("layout_desc") or c.get("lay") or "")[:300],
            type_desc=str(c.get("type_desc") or c.get("type") or "")[:300],
            palette=_norm_pal(list(c.get("palette") or c.get("pal") or [])),
            rationale=str(c.get("rationale") or c.get("why") or "")[:2000],
            head=str(c.get("head") or "")[:300] or (project.prompt or "")[:60],
            secs=list(c.get("secs") or ["Overview", "Details", "Next steps"])[:6],
            cta=str(c.get("cta") or "Get started")[:100],
            score=int(c.get("score") or (100 - i * 10)),
            extra={
                "section_copy": [
                    str(x).strip()[:360]
                    for x in (c.get("section_copy") or [])[:6]
                    if str(x).strip()
                ],
                "image_directions": [
                    str(x).strip()[:500]
                    for x in (c.get("image_directions") or [])[:6]
                    if str(x).strip()
                ],
            },
        )
        db.add(row)
        saved.append(row)
    await db.flush()
    if len(saved) < 1:
        raise AIError("No valid concepts could be saved", code="ai_empty")
    return saved


def concept_to_dict(c: DesignConcept) -> Dict[str, Any]:
    return {
        "id": c.id,
        "name": c.name,
        "role": c.role,
        "layout_key": c.layout_key,
        "layout_desc": c.layout_desc,
        "type_desc": c.type_desc,
        "palette": c.palette,
        "rationale": c.rationale,
        "head": c.head,
        "secs": c.secs,
        "cta": c.cta,
        "score": c.score,
        "extra": c.extra or {},
        # aliases used by builder
        "l": c.layout_key,
        "pal": c.palette,
    }
