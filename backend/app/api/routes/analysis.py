"""Prompt analysis, clarifications, and professional brief endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.errors import AIConfigError, AIError
from app.core.database import get_db
from app.core.security import require_project_owner
from app.models.analysis import PromptAnalysis
from app.models.project import Project
from app.models.reference import Reference
from app.schemas.analysis import (
    AnalyseRequest,
    AnalysisOut,
    BriefOut,
    ClarificationAnswersIn,
    ClarificationOut,
    FacetOut,
    QuestionOut,
)
from app.services import prompt_analysis as pa

router = APIRouter(tags=["analysis"])


def _utcnow():
    return datetime.now(timezone.utc)


def _facet_models(facets: List[Dict[str, Any]]) -> List[FacetOut]:
    return [FacetOut.model_validate(f) for f in facets]


def _question_models(questions: List[Dict[str, Any]]) -> List[QuestionOut]:
    return [QuestionOut.model_validate(q) for q in questions]


async def _get_or_create_analysis(db: AsyncSession, project_id: str) -> PromptAnalysis:
    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project_id)
    )
    row = result.scalar_one_or_none()
    if row:
        return row
    row = PromptAnalysis(project_id=project_id)
    db.add(row)
    await db.flush()
    return row


def _analysis_status(facets: List[Dict[str, Any]], answers: Dict[str, str]) -> str:
    open_required = [
        f
        for f in facets
        if f.get("st") != "Confirmed"
        and f.get("k") not in answers
        and f.get("k") not in ("typography", "tech", "constraints", "refs", "refsuse")
    ]
    if open_required:
        return "needs-clarification"
    return "completed"


@router.post(
    "/projects/{project_id}/analyse",
    response_model=AnalysisOut,
    status_code=status.HTTP_200_OK,
    summary="Run prompt analysis",
)
async def analyse_project(
    body: AnalyseRequest = AnalyseRequest(),
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    prompt = (body.prompt if body.prompt is not None else project.prompt) or ""
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(400, detail="Project has no prompt to analyse")

    # Persist prompt if client sent an override
    if body.prompt is not None and body.prompt.strip() != (project.prompt or ""):
        project.prompt = body.prompt.strip()

    try:
        refs_result = await db.execute(
            select(Reference).where(Reference.project_id == project.id)
        )
        ref_names = [ref.name for ref in refs_result.scalars().all()]
        result = await pa.analyse_prompt(
            prompt, mode=project.mode, ref_names=ref_names
        )
    except AIConfigError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    except AIError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail=f"AI analysis failed: {exc.message}",
        ) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc

    facets = result["facets"]
    questions = result["questions"]
    conflicts = result["conflicts"]
    assumptions = result["assumptions"]

    row = await _get_or_create_analysis(db, project.id)
    row.facets = facets
    row.questions = questions
    row.conflicts = conflicts
    row.assumptions = assumptions
    row.raw_ai = {
        "model": result.get("model"),
        "provider": result.get("provider"),
        "usage": result.get("usage"),
    }
    row.updated_at = _utcnow()

    st = _analysis_status(facets, project.answers or {})
    project.status = st
    project.updated_at = _utcnow()

    await db.flush()

    return AnalysisOut(
        project_id=project.id,
        facets=_facet_models(facets),
        questions=_question_models(questions),
        conflicts=conflicts,
        assumptions=assumptions,
        status=st,
        model=result.get("model"),
        provider=result.get("provider"),
    )


@router.get("/projects/{project_id}/analysis", response_model=AnalysisOut)
async def get_analysis(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project.id)
    )
    row = result.scalar_one_or_none()
    if not row or not row.facets:
        raise HTTPException(404, detail="No analysis stored for this project")

    facets = row.facets or []
    questions = row.questions or pa.questions_from_facets(facets)
    return AnalysisOut(
        project_id=project.id,
        facets=_facet_models(facets),
        questions=_question_models(questions),
        conflicts=row.conflicts or [],
        assumptions=row.assumptions or [],
        status=_analysis_status(facets, project.answers or {}),
        model=(row.raw_ai or {}).get("model"),
        provider=(row.raw_ai or {}).get("provider"),
    )


@router.put(
    "/projects/{project_id}/clarifications",
    response_model=ClarificationOut,
    summary="Save clarification answers",
)
async def save_clarifications(
    body: ClarificationAnswersIn,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    current = dict(project.answers or {})
    incoming = {str(k): str(v) for k, v in (body.answers or {}).items() if str(v).strip()}

    if body.merge:
        current.update(incoming)
    else:
        current = incoming

    # Allow explicit skip of optional keys via empty string removal already handled
    project.answers = current
    project.updated_at = _utcnow()

    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project.id)
    )
    row = result.scalar_one_or_none()
    facets = (row.facets if row else None) or []
    questions = (row.questions if row else None) or pa.questions_from_facets(facets)

    # Update project status based on remaining open required questions
    if facets:
        project.status = _analysis_status(facets, current)

    open_count = sum(
        1
        for q in questions
        if q.get("k") not in current and not q.get("optional")
    )

    await db.flush()
    return ClarificationOut(
        project_id=project.id,
        answers=current,
        questions=_question_models(questions),
        open_count=open_count,
    )


@router.get("/projects/{project_id}/clarifications", response_model=ClarificationOut)
async def get_clarifications(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project.id)
    )
    row = result.scalar_one_or_none()
    facets = (row.facets if row else None) or []
    questions = (row.questions if row else None) or pa.questions_from_facets(facets)
    answers = project.answers or {}
    open_count = sum(
        1 for q in questions if q.get("k") not in answers and not q.get("optional")
    )
    return ClarificationOut(
        project_id=project.id,
        answers=answers,
        questions=_question_models(questions),
        open_count=open_count,
    )


@router.post(
    "/projects/{project_id}/brief",
    response_model=BriefOut,
    summary="Generate and persist professional brief",
)
async def generate_brief(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project.id)
    )
    row = result.scalar_one_or_none()
    if not row or not row.facets:
        raise HTTPException(
            400,
            detail="Run analysis before generating a brief (POST .../analyse)",
        )

    facets = row.facets or []
    questions = row.questions or pa.questions_from_facets(facets)
    conflicts = row.conflicts or []
    assumptions = row.assumptions or []
    answers = project.answers or {}

    brief = pa.build_professional_brief(
        prompt=project.prompt or "",
        facets=facets,
        answers=answers,
        conflicts=conflicts,
        assumptions=assumptions,
        questions=questions,
        project_name=project.name or "Untitled project",
    )
    text = pa.brief_to_text(brief, answers=answers)

    project.brief_data = brief
    project.brief_text = text
    project.updated_at = _utcnow()
    await db.flush()

    return BriefOut(
        project_id=project.id,
        brief=brief,
        brief_text=text,
        conflicts=conflicts,
        assumptions=assumptions,
    )


@router.get("/projects/{project_id}/brief", response_model=BriefOut)
async def get_brief(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    if not project.brief_data and not project.brief_text:
        raise HTTPException(404, detail="No brief stored for this project")

    result = await db.execute(
        select(PromptAnalysis).where(PromptAnalysis.project_id == project.id)
    )
    row = result.scalar_one_or_none()
    return BriefOut(
        project_id=project.id,
        brief=project.brief_data or {},
        brief_text=project.brief_text or "",
        conflicts=(row.conflicts if row else None) or [],
        assumptions=(row.assumptions if row else None) or [],
    )
