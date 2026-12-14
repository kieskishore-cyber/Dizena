"""Four-mode website design workflows connecting Phases 3–5 services."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.errors import AIConfigError, AIError
from app.core.config import get_settings
from app.models.analysis import PromptAnalysis
from app.models.concept import DesignConcept
from app.models.project import Project
from app.models.reference import Reference
from app.services import concept_service as cs
from app.services import prompt_analysis as pa
from app.services import research_service as research
from app.services.image_generation import (
    generate_content_image_data_uri,
    generate_hero_image_data_uri,
)
from app.services.project_service import save_version
from app.services.website_generator import build_design_document

logger = logging.getLogger("dizena.workflow")


def _utcnow():
    return datetime.now(timezone.utc)


async def _load_analysis(db: AsyncSession, project_id: str) -> Optional[PromptAnalysis]:
    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project_id)
    )
    return result.scalar_one_or_none()


async def ensure_analysis(db: AsyncSession, project: Project) -> Dict[str, Any]:
    row = await _load_analysis(db, project.id)
    if row and row.facets:
        return {
            "facets": row.facets,
            "questions": row.questions or [],
            "conflicts": row.conflicts or [],
            "assumptions": row.assumptions or [],
        }
    result = await pa.analyse_prompt(project.prompt or "", mode=project.mode)
    if row is None:
        row = PromptAnalysis(project_id=project.id)
        db.add(row)
    row.facets = result["facets"]
    row.questions = result["questions"]
    row.conflicts = result["conflicts"]
    row.assumptions = result["assumptions"]
    row.raw_ai = {
        "model": result.get("model"),
        "provider": result.get("provider"),
        "usage": result.get("usage"),
    }
    row.updated_at = _utcnow()
    await db.flush()
    return result


async def _reference_notes(db: AsyncSession, project_id: str) -> str:
    result = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    refs = list(result.scalars().all())
    if not refs:
        return ""
    parts = []
    for r in refs[:5]:
        insp = r.inspection or {}
        parts.append(
            f"- {r.ref_type} {r.name}: detail={r.detail[:500]}, "
            f"colours={insp.get('colours', [])[:6]}, "
            f"headings={[h.get('text') for h in (insp.get('headings') or [])[:4]]}, "
            f"patterns={insp.get('patterns', [])}"
        )
    return "\n".join(parts)


async def generate_website_for_concept(
    db: AsyncSession,
    project: Project,
    concept: DesignConcept,
) -> Dict[str, Any]:
    cdict = cs.concept_to_dict(concept)
    doc = build_design_document(cdict, prompt=project.prompt or "")
    image_status = "disabled"
    generated_count = 0
    image_targets = [
        element
        for group in doc.groups
        for element in group.kids
        if element.type == "image"
    ]
    image_total = len(image_targets)
    settings = get_settings()

    if settings.ai_image_generation_enabled and image_targets:
        extra = cdict.get("extra") or {}
        image_directions = list(extra.get("image_directions") or [])
        section_names = list(cdict.get("secs") or [])
        semaphore = asyncio.Semaphore(2)

        async def generate_for_element(element):
            async with semaphore:
                if element.name == "Hero image":
                    return await generate_hero_image_data_uri(
                        project_prompt=project.prompt or "",
                        concept_name=concept.name,
                        layout_description=concept.layout_desc or "",
                        typography_direction=concept.type_desc or "",
                        palette=list(concept.palette or []),
                    )

                # Card images are generated for their specific section instead of
                # reusing the hero image or inserting unrelated stock photography.
                try:
                    card_index = int(element.name.split()[1]) - 1
                except (IndexError, ValueError):
                    card_index = 0
                section_title = (
                    section_names[card_index]
                    if 0 <= card_index < len(section_names)
                    else f"Section {card_index + 1}"
                )
                visual_direction = (
                    image_directions[card_index]
                    if 0 <= card_index < len(image_directions)
                    else f"A polished visual scene representing {section_title}"
                )
                return await generate_content_image_data_uri(
                    project_prompt=project.prompt or "",
                    concept_name=concept.name,
                    section_title=section_title,
                    visual_direction=visual_direction,
                    palette=list(concept.palette or []),
                )

        results = await asyncio.gather(
            *(generate_for_element(element) for element in image_targets),
            return_exceptions=True,
        )
        for element, result in zip(image_targets, results):
            if isinstance(result, BaseException):
                logger.warning(
                    "Image generation failed for project %s, asset %s (%s)",
                    project.id,
                    element.name,
                    type(result).__name__,
                )
                continue
            element.src = result
            generated_count += 1

        if generated_count == image_total:
            image_status = "generated"
        elif generated_count:
            image_status = "partial"
        else:
            image_status = "failed"
    elif not settings.ai_image_generation_enabled:
        image_status = "disabled"
    else:
        image_status = "no_image_slot"

    version = await save_version(
        db,
        project,
        doc.model_dump(),
        label=f"Generated · {concept.name}",
        concept_name=concept.name,
        concept_id=concept.id,
    )
    project.status = "completed"
    project.updated_at = _utcnow()
    await db.flush()
    return {
        "version_id": version.id,
        "design_document": doc,
        "concept": cdict,
        "label": version.label,
        "image_generation_status": image_status,
        "image_generation_count": generated_count,
        "image_generation_total": image_total,
    }


async def run_mode_workflow(
    db: AsyncSession,
    project: Project,
    *,
    auto_select_first_concept: bool = True,
) -> Dict[str, Any]:
    """Execute the mode-specific pipeline. No fake success on AI failure."""
    mode = int(project.mode or 0)
    limits: List[str] = list(project.limits or [])
    out: Dict[str, Any] = {
        "project_id": project.id,
        "mode": mode,
        "status": "processing",
        "limits": limits,
        "message": "",
        "image_generation_status": "not_attempted",
        "image_generation_count": 0,
        "image_generation_total": 0,
    }

    project.status = "processing"
    await db.flush()

    try:
        analysis = None
        # Modes 0,2,3 always analyse; mode 1 (refs) also benefits from analysis
        analysis = await ensure_analysis(db, project)
        out["analysis"] = {
            "facets": analysis["facets"],
            "questions": analysis.get("questions") or [],
            "conflicts": analysis.get("conflicts") or [],
        }

        # Clarification gate for modes 2 and 3 (frontend modes 2=Prompt Analysis, 3=Complete)
        # Frontend MODES: 0 Prompt to Design, 1 Prompt+Sample, 2 Prompt Analysis, 3 Complete
        if mode in (2, 3):
            answers = project.answers or {}
            open_req = [
                q
                for q in (analysis.get("questions") or [])
                if q.get("k") not in answers and not q.get("optional")
            ]
            if open_req:
                project.status = "needs-clarification"
                out["status"] = "needs-clarification"
                out["message"] = (
                    f"{len(open_req)} required clarification(s) still open. "
                    "Save answers via PUT /clarifications, then re-run workflow."
                )
                await db.flush()
                return out

        # Research only for complete mode when configured
        if mode == 3:
            try:
                if research.research_status()["configured"]:
                    res = await research.search_comparable_sites(
                        (project.prompt or "")[:200], limit=5
                    )
                    out["research_sources"] = res.get("sources") or []
                else:
                    limits.append(
                        "Research provider is not configured, so comparable sites were not fetched"
                    )
            except Exception as exc:
                limits.append(f"Research skipped: {exc}")

        ref_notes = await _reference_notes(db, project.id)
        if mode == 1 and not ref_notes:
            limits.append(
                "No design references were attached, so the design was generated from the prompt alone."
            )

        concepts = await cs.generate_concepts(
            db,
            project,
            analysis_facets=analysis.get("facets") if analysis else None,
            reference_notes=ref_notes or None,
        )
        out["concepts"] = [cs.concept_to_dict(c) for c in concepts]

        # Professional brief for modes 2 and 3
        if mode in (2, 3) and analysis:
            brief = pa.build_professional_brief(
                prompt=project.prompt or "",
                facets=analysis["facets"],
                answers=project.answers or {},
                conflicts=analysis.get("conflicts") or [],
                assumptions=analysis.get("assumptions") or [],
                questions=analysis.get("questions") or [],
                project_name=project.name or "Untitled project",
                direction={
                    "name": concepts[0].name,
                    "lay": concepts[0].layout_desc,
                    "type": concepts[0].type_desc,
                    "pal": concepts[0].palette,
                    "secs": concepts[0].secs,
                },
            )
            text = pa.brief_to_text(brief, answers=project.answers or {}, direction={
                "name": concepts[0].name,
                "lay": concepts[0].layout_desc,
                "type": concepts[0].type_desc,
                "pal": concepts[0].palette,
            })
            project.brief_data = brief
            project.brief_text = text
            out["brief_text"] = text

        if auto_select_first_concept and concepts:
            gen = await generate_website_for_concept(db, project, concepts[0])
            out["version_id"] = gen["version_id"]
            out["design_document"] = gen["design_document"].model_dump()
            out["image_generation_status"] = gen["image_generation_status"]
            out["image_generation_count"] = gen["image_generation_count"]
            out["image_generation_total"] = gen["image_generation_total"]
            out["status"] = "completed"
            out["message"] = (
                f"Generated design from concept «{concepts[0].name}» with "
                f"{gen['image_generation_count']} of {gen['image_generation_total']} AI images"
            )
            if gen["image_generation_status"] in ("partial", "failed"):
                limits.append(
                    f"Only {gen['image_generation_count']} of {gen['image_generation_total']} "
                    "AI images were generated. Check Render logs for the image-model error."
                )
        else:
            project.status = "partial"
            out["status"] = "partial"
            out["message"] = "Concepts ready; select one to generate the website design"

        project.limits = limits
        out["limits"] = limits
        await db.flush()
        return out

    except AIConfigError as exc:
        project.status = "failed"
        out["status"] = "failed"
        out["message"] = exc.message
        await db.flush()
        return out
    except AIError as exc:
        project.status = "failed"
        out["status"] = "failed"
        out["message"] = f"AI generation failed: {exc.message}"
        await db.flush()
        return out
