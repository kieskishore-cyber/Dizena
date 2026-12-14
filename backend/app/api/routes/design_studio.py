"""Concepts, website generation, versions, refinements, workflows."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.errors import AIConfigError, AIError
from app.core.database import get_db
from app.core.security import require_project_owner
from app.models.concept import DesignConcept
from app.models.project import Project
from app.models.version import DesignVersion
from app.schemas.design import (
    ConceptOut,
    ConceptsOut,
    DesignDocument,
    GenerateWebsiteIn,
    GenerateWebsiteOut,
    WorkflowOut,
)
from app.schemas.version import (
    DesignUpdateIn,
    RefinementApplyOut,
    RefinementIn,
    RefinementProposalOut,
    VersionCreateIn,
    VersionListOut,
    VersionOut,
    VersionSummaryOut,
)
from app.services import concept_service as cs
from app.services import refinement_service as refine
from app.services import version_service as vs
from app.services import workflow_service as wf
from app.utils.storage import get_storage

router = APIRouter(tags=["design"])


def _concept_out(c: DesignConcept) -> ConceptOut:
    return ConceptOut(
        id=c.id,
        name=c.name,
        role=c.role or "",
        layout_key=c.layout_key or "clean",
        layout_desc=c.layout_desc or "",
        type_desc=c.type_desc or "",
        palette=list(c.palette or []),
        rationale=c.rationale or "",
        head=c.head or "",
        secs=list(c.secs or []),
        cta=c.cta or "Get started",
        score=int(c.score or 0),
    )


def _version_out(v: DesignVersion, *, include_doc: bool = True) -> VersionOut:
    doc = None
    if include_doc and v.design_document is not None:
        doc = DesignDocument.model_validate(v.design_document)
    return VersionOut(
        id=v.id,
        project_id=v.project_id,
        version_number=v.version_number,
        label=v.label,
        concept_id=v.concept_id,
        concept_name=v.concept_name,
        is_current=v.is_current,
        created_at=v.created_at,
        design_document=doc,
    )


def _version_summary(v: DesignVersion) -> VersionSummaryOut:
    return VersionSummaryOut(
        id=v.id,
        project_id=v.project_id,
        version_number=v.version_number,
        label=v.label,
        concept_name=v.concept_name,
        is_current=v.is_current,
        created_at=v.created_at,
    )


# ----- concepts / website / workflow (Phase 6) -----


@router.post("/projects/{project_id}/concepts", response_model=ConceptsOut)
async def create_concepts(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        rows = await cs.generate_concepts(db, project)
    except AIConfigError as exc:
        raise HTTPException(503, detail=exc.message) from exc
    except AIError as exc:
        raise HTTPException(502, detail=exc.message) from exc
    return ConceptsOut(project_id=project.id, concepts=[_concept_out(c) for c in rows])


@router.get("/projects/{project_id}/concepts", response_model=ConceptsOut)
async def list_concepts(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(DesignConcept).where(DesignConcept.project_id == project.id)
    )
    rows = list(result.scalars().all())
    return ConceptsOut(project_id=project.id, concepts=[_concept_out(c) for c in rows])


@router.post("/projects/{project_id}/website", response_model=GenerateWebsiteOut)
async def generate_website(
    body: GenerateWebsiteIn = GenerateWebsiteIn(),
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(DesignConcept).where(DesignConcept.project_id == project.id)
    )
    concepts = list(result.scalars().all())
    if not concepts:
        raise HTTPException(400, detail="No concepts available — POST /concepts first")
    concept = None
    if body.concept_id:
        concept = next((c for c in concepts if c.id == body.concept_id), None)
    elif body.concept_index is not None and 0 <= body.concept_index < len(concepts):
        concept = concepts[body.concept_index]
    else:
        concept = concepts[0]
    if not concept:
        raise HTTPException(404, detail="Concept not found")
    gen = await wf.generate_website_for_concept(db, project, concept)
    return GenerateWebsiteOut(
        project_id=project.id,
        version_id=gen["version_id"],
        concept=_concept_out(concept),
        design_document=gen["design_document"],
        label=gen["label"],
        image_generation_status=gen["image_generation_status"],
        image_generation_count=gen["image_generation_count"],
        image_generation_total=gen["image_generation_total"],
    )


@router.post("/projects/{project_id}/workflow", response_model=WorkflowOut)
async def run_workflow(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    if not (project.prompt or "").strip():
        raise HTTPException(400, detail="Project has no prompt")
    result = await wf.run_mode_workflow(db, project)
    doc = result.get("design_document")
    return WorkflowOut(
        project_id=result["project_id"],
        mode=result["mode"],
        status=result["status"],
        analysis=result.get("analysis"),
        concepts=[ConceptOut(**c) for c in (result.get("concepts") or [])],
        brief_text=result.get("brief_text"),
        version_id=result.get("version_id"),
        design_document=DesignDocument.model_validate(doc) if doc else None,
        image_generation_status=result.get("image_generation_status", "not_attempted"),
        image_generation_count=result.get("image_generation_count", 0),
        image_generation_total=result.get("image_generation_total", 0),
        limits=result.get("limits") or [],
        message=result.get("message") or "",
    )


# ----- versions (Phase 7) -----


@router.get("/projects/{project_id}/versions", response_model=VersionListOut)
async def list_versions(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    rows = await vs.list_versions(db, project.id)
    return VersionListOut(
        versions=[_version_summary(v) for v in rows],
        total=len(rows),
        active_version_id=project.active_version_id,
    )


@router.post(
    "/projects/{project_id}/versions",
    response_model=VersionOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_version(
    body: VersionCreateIn,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        ver = await vs.create_version(
            db,
            project,
            body.design_document,
            label=body.label,
            set_active=body.set_active,
        )
    except Exception as exc:
        raise HTTPException(400, detail=f"Invalid design document: {exc}") from exc
    return _version_out(ver)


@router.get("/projects/{project_id}/versions/current", response_model=VersionOut)
async def current_version(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    if not project.active_version_id:
        raise HTTPException(404, detail="No active design version")
    ver = await vs.get_version(db, project.id, project.active_version_id)
    if not ver:
        raise HTTPException(404, detail="Active version missing")
    return _version_out(ver)


@router.get("/projects/{project_id}/versions/{version_id}", response_model=VersionOut)
async def get_version(
    version_id: str,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    ver = await vs.get_version(db, project.id, version_id)
    if not ver:
        raise HTTPException(404, detail="Version not found")
    return _version_out(ver)


@router.put(
    "/projects/{project_id}/versions/{version_id}/design",
    response_model=VersionOut,
    summary="Save design document (in place or as new version)",
)
async def put_design(
    version_id: str,
    body: DesignUpdateIn,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    ver = await vs.get_version(db, project.id, version_id)
    if not ver:
        raise HTTPException(404, detail="Version not found")
    try:
        ver = await vs.update_version_design(
            db,
            project,
            ver,
            body.design_document,
            create_new_version=body.create_new_version,
            label=body.label,
        )
    except Exception as exc:
        raise HTTPException(400, detail=f"Invalid design document: {exc}") from exc
    return _version_out(ver)


@router.post(
    "/projects/{project_id}/versions/{version_id}/restore",
    response_model=VersionOut,
    summary="Restore a prior version (creates a new current snapshot)",
)
async def restore_version(
    version_id: str,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    ver = await vs.get_version(db, project.id, version_id)
    if not ver:
        raise HTTPException(404, detail="Version not found")
    restored = await vs.restore_version(db, project, ver)
    return _version_out(restored)


# ----- AI refinements -----


@router.post(
    "/projects/{project_id}/refinements",
    response_model=RefinementProposalOut,
    summary="Propose an AI design refinement (does not apply until confirmed)",
)
async def create_refinement(
    body: RefinementIn,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    vid = body.version_id or project.active_version_id
    if not vid:
        raise HTTPException(400, detail="No version available to refine")
    ver = await vs.get_version(db, project.id, vid)
    if not ver:
        raise HTTPException(404, detail="Version not found")
    try:
        rec = await refine.propose_refinement(db, project, ver, body.instruction)
    except AIConfigError as exc:
        raise HTTPException(503, detail=exc.message) from exc
    except AIError as exc:
        raise HTTPException(502, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    return RefinementProposalOut(
        id=rec["id"],
        project_id=rec["project_id"],
        base_version_id=rec["base_version_id"],
        instruction=rec["instruction"],
        summary=rec["summary"],
        notes=rec["notes"],
        design_document=DesignDocument.model_validate(rec["design_document"]),
        status=rec["status"],
        created_at=rec["created_at"],
        model=rec.get("model"),
        provider=rec.get("provider"),
    )


@router.post(
    "/projects/{project_id}/refinements/{proposal_id}/apply",
    response_model=RefinementApplyOut,
)
async def apply_refinement(
    proposal_id: str,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        ver = await refine.apply_proposal(db, project, proposal_id)
    except KeyError:
        raise HTTPException(404, detail="Proposal not found") from None
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    return RefinementApplyOut(
        proposal_id=proposal_id,
        status="applied",
        version=_version_out(ver),
    )


@router.post(
    "/projects/{project_id}/refinements/{proposal_id}/discard",
    response_model=RefinementProposalOut,
)
async def discard_refinement(
    proposal_id: str,
    project: Project = Depends(require_project_owner),
):
    try:
        rec = refine.discard_proposal(project.id, proposal_id)
    except KeyError:
        raise HTTPException(404, detail="Proposal not found") from None
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    return RefinementProposalOut(
        id=rec["id"],
        project_id=rec["project_id"],
        base_version_id=rec["base_version_id"],
        instruction=rec["instruction"],
        summary=rec["summary"],
        notes=rec["notes"],
        design_document=DesignDocument.model_validate(rec["design_document"]),
        status=rec["status"],
        created_at=rec["created_at"],
        model=rec.get("model"),
        provider=rec.get("provider"),
    )


# ----- durable studio assets -----


@router.post(
    "/projects/{project_id}/assets",
    status_code=status.HTTP_201_CREATED,
    summary="Upload a durable Studio image asset",
)
async def upload_asset(
    file: UploadFile = File(...),
    project: Project = Depends(require_project_owner),
):
    from app.utils.image_validate import detect_image_mime
    from app.core.config import get_settings

    data = await file.read()
    settings = get_settings()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(400, detail="File exceeds size limit")
    try:
        mime, _ = detect_image_mime(data, file.filename or "asset.png")
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    rel = get_storage().save(
        project.id, data, filename=file.filename or "asset.png", subdir="studio"
    )
    # Public-ish path the Studio can store in element.src
    url_path = f"/api/projects/{project.id}/assets/{rel.split('/')[-1]}"
    return {
        "path": rel,
        "url": url_path,
        "filename": file.filename,
        "mime_type": mime,
        "file_size": len(data),
    }


@router.get("/projects/{project_id}/assets/{filename}")
async def get_asset(
    filename: str,
    project: Project = Depends(require_project_owner),
):
    from fastapi.responses import FileResponse
    from pathlib import Path as P

    # Resolve under project studio dir only
    storage = get_storage()
    candidate = f"projects/{project.id}/studio/{filename}"
    try:
        abs_path = storage.absolute_path(candidate)
    except ValueError:
        raise HTTPException(400, detail="Invalid asset path") from None
    if not abs_path.exists():
        raise HTTPException(404, detail="Asset not found")
    return FileResponse(abs_path)
