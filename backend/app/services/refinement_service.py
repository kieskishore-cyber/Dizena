"""AI design refinement — proposals only until the user applies them."""
from __future__ import annotations

import copy
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIMessage, AIRequest
from app.ai.errors import AIConfigError, AIError
from app.ai.factory import get_ai_provider, provider_status
from app.models.project import Project
from app.models.version import DesignVersion
from app.schemas.design import DesignDocument
from app.services import version_service as vs

logger = logging.getLogger("dizena.refinement")

# In-memory proposal store keyed by proposal_id (Phase 7).
# Survives within process; apply/discard is explicit.
_PROPOSALS: Dict[str, Dict[str, Any]] = {}


REFINE_SYSTEM = """You are DIZENA's design refinement engine.
You receive the current Studio design document JSON and a user instruction.
Return STRICT JSON:
{
  "summary": "one sentence describing the change",
  "design_document": { ... full updated design document ... },
  "notes": ["short notes about what changed"]
}

Rules:
1. Preserve the document contract: v, name, bg, pal, groups[].kids[] with
   id, r, type, name, text, href, src, sz, st, g (desktop/tablet/mobile).
2. Keep element ids stable when the element still exists; new elements get new ids.
3. Do not include executable JavaScript.
4. Only change what the instruction asks for.
5. Responsive geometry must remain present for desktop, tablet, mobile.
6. Palette entries are hex colours.
"""


def _utcnow():
    return datetime.now(timezone.utc)


async def propose_refinement(
    db: AsyncSession,
    project: Project,
    version: DesignVersion,
    instruction: str,
) -> Dict[str, Any]:
    instruction = (instruction or "").strip()
    if not instruction:
        raise ValueError("Refinement instruction is empty")
    if not provider_status()["configured"]:
        raise AIConfigError(
            "No AI provider is configured. Set AI_PROVIDER, AI_MODEL, and AI_API_KEY "
            "before requesting refinements."
        )

    current = DesignDocument.model_validate(version.design_document or {})
    provider = get_ai_provider()
    resp = await provider.complete(
        AIRequest(
            messages=[
                AIMessage(role="system", content=REFINE_SYSTEM),
                AIMessage(
                    role="user",
                    content=(
                        f"Instruction:\n{instruction}\n\n"
                        f"Current design document:\n{json.dumps(current.model_dump(), ensure_ascii=False)}"
                    ),
                ),
            ],
            response_format={"type": "json_object"},
            temperature=0.4,
        )
    )
    try:
        data = json.loads(resp.content)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", resp.content)
        if not m:
            raise AIError("Refinement response was not valid JSON", code="ai_parse")
        data = json.loads(m.group(0))

    proposed_raw = data.get("design_document") or data.get("document")
    if not proposed_raw:
        raise AIError("Refinement response missing design_document", code="ai_empty")

    proposed = DesignDocument.model_validate(proposed_raw)
    proposal_id = str(uuid.uuid4())
    record = {
        "id": proposal_id,
        "project_id": project.id,
        "base_version_id": version.id,
        "instruction": instruction,
        "summary": str(data.get("summary") or "Proposed design change")[:500],
        "notes": list(data.get("notes") or [])[:20],
        "design_document": proposed.model_dump(),
        "status": "proposed",  # proposed | applied | discarded
        "created_at": _utcnow().isoformat(),
        "model": resp.model,
        "provider": resp.provider,
    }
    _PROPOSALS[proposal_id] = record
    return record


def get_proposal(proposal_id: str) -> Optional[Dict[str, Any]]:
    return _PROPOSALS.get(proposal_id)


async def apply_proposal(
    db: AsyncSession,
    project: Project,
    proposal_id: str,
) -> DesignVersion:
    rec = _PROPOSALS.get(proposal_id)
    if not rec or rec["project_id"] != project.id:
        raise KeyError("Proposal not found")
    if rec["status"] != "proposed":
        raise ValueError(f"Proposal is already {rec['status']}")

    version = await vs.create_version(
        db,
        project,
        rec["design_document"],
        label=f"AI refinement · {rec['summary']}"[:300],
        set_active=True,
    )
    rec["status"] = "applied"
    rec["applied_version_id"] = version.id
    return version


def discard_proposal(project_id: str, proposal_id: str) -> Dict[str, Any]:
    rec = _PROPOSALS.get(proposal_id)
    if not rec or rec["project_id"] != project_id:
        raise KeyError("Proposal not found")
    if rec["status"] != "proposed":
        raise ValueError(f"Proposal is already {rec['status']}")
    rec["status"] = "discarded"
    return rec


def clear_proposals() -> None:
    """Test helper."""
    _PROPOSALS.clear()
