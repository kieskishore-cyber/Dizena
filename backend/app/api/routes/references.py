"""Reference upload / URL inspection / research endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_project_owner
from app.models.project import Project
from app.models.reference import Reference
from app.schemas.reference import (
    ReferenceListOut,
    ReferenceOut,
    ResearchOut,
    ResearchRequest,
    SampleReferenceIn,
    UrlReferenceIn,
)
from app.services import reference_service as rs
from app.services import research_service as research

router = APIRouter(tags=["references"])


def _out(ref) -> ReferenceOut:
    return ReferenceOut.model_validate(ref)


@router.get("/projects/{project_id}/references", response_model=ReferenceListOut)
async def list_refs(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    rows = await rs.list_references(db, project.id)
    return ReferenceListOut(references=[_out(r) for r in rows], total=len(rows))



@router.post(
    "/projects/{project_id}/references/sample",
    response_model=ReferenceOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_sample_reference(
    body: SampleReferenceIn,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    """Persist a selected DIZENA gallery sample as structured design guidance."""
    row = Reference(
        project_id=project.id,
        ref_type="sample",
        name=body.name.strip(),
        detail=body.detail.strip(),
        inspection={
            "kind": "sample",
            "colours": body.colours[:8],
            "patterns": body.patterns[:8],
            "headings": [],
        },
    )
    db.add(row)
    await db.flush()
    return _out(row)


@router.post(
    "/projects/{project_id}/references/url",
    response_model=ReferenceOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_url(
    body: UrlReferenceIn,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        ref = await rs.add_url_reference(db, project.id, body.url)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch URL: {exc}",
        ) from exc
    return _out(ref)


@router.post(
    "/projects/{project_id}/references/upload",
    response_model=ReferenceOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_ref(
    file: UploadFile = File(...),
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    data = await file.read()
    try:
        ref = await rs.add_upload_reference(
            db,
            project.id,
            filename=file.filename or "upload",
            content_type=file.content_type,
            data=data,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _out(ref)


@router.delete(
    "/projects/{project_id}/references/{reference_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_ref(
    reference_id: str,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    ref = await rs.get_reference(db, project.id, reference_id)
    if not ref:
        raise HTTPException(404, detail="Reference not found")
    await rs.delete_reference(db, ref)


@router.post(
    "/projects/{project_id}/research",
    response_model=ResearchOut,
    summary="Search comparable sites (requires research provider)",
)
async def run_research(
    body: ResearchRequest,
    project: Project = Depends(require_project_owner),
):
    try:
        result = await research.search_comparable_sites(body.query, limit=body.limit)
    except research.ResearchNotConfigured as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, detail=f"Research provider failed: {exc}") from exc
    return ResearchOut(**result)
