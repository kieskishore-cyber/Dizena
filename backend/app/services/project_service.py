"""Project CRUD and localStorage migration helpers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import PromptAnalysis
from app.models.concept import DesignConcept
from app.models.project import Project
from app.models.version import DesignVersion


async def create_project(
    db: AsyncSession,
    session_id: str,
    mode: int,
    prompt: str = "",
    name: Optional[str] = None,
    answers: Optional[Dict[str, str]] = None,
) -> Project:
    project = Project(
        session_id=session_id,
        mode=mode,
        prompt=prompt or "",
        name=name or "Untitled project",
        answers=answers or {},
        status="draft",
    )
    db.add(project)
    await db.flush()
    return project


async def get_project(db: AsyncSession, project_id: str) -> Optional[Project]:
    result = await db.execute(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.analysis),
            selectinload(Project.references),
            selectinload(Project.concepts),
            selectinload(Project.versions),
            selectinload(Project.jobs),
        )
    )
    return result.scalar_one_or_none()


async def list_projects(db: AsyncSession, session_id: str) -> List[Project]:
    result = await db.execute(
        select(Project)
        .where(Project.session_id == session_id)
        .order_by(Project.updated_at.desc())
    )
    return list(result.scalars().all())


async def update_project(db: AsyncSession, project: Project, data: Dict[str, Any]) -> Project:
    for key, value in data.items():
        if value is not None and hasattr(project, key):
            setattr(project, key, value)
    project.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return project


async def delete_project(db: AsyncSession, project: Project) -> None:
    await db.delete(project)
    await db.flush()


async def save_version(
    db: AsyncSession,
    project: Project,
    design_document: Dict[str, Any],
    label: str,
    concept_name: Optional[str] = None,
    concept_id: Optional[str] = None,
) -> DesignVersion:
    result = await db.execute(
        select(DesignVersion).where(DesignVersion.project_id == project.id)
    )
    existing = list(result.scalars().all())
    for v in existing:
        if v.is_current:
            v.is_current = False
    version = DesignVersion(
        project_id=project.id,
        version_number=len(existing) + 1,
        label=label,
        concept_id=concept_id,
        concept_name=concept_name,
        design_document=design_document,
        is_current=True,
    )
    db.add(version)
    await db.flush()
    project.active_version_id = version.id
    project.updated_at = datetime.now(timezone.utc)
    return version


async def migrate_from_local(
    db: AsyncSession,
    session_id: str,
    local_project: Dict[str, Any],
    local_studio: Optional[Dict[str, Any]] = None,
) -> tuple[Project, int]:
    """Import frontend localStorage payload. Does not touch the browser."""
    prompt = local_project.get("prompt") or ""
    mode = int(local_project.get("mode") or 0)
    name = "Migrated project"
    versions = local_project.get("versions") or []
    vi = int(local_project.get("vi") or 0)
    if versions:
        idx = vi if 0 <= vi < len(versions) else 0
        doc = (versions[idx].get("doc") or versions[idx].get("design_document") or {})
        if isinstance(doc, dict) and doc.get("name"):
            name = str(doc["name"])[:200]

    project = await create_project(
        db,
        session_id=session_id,
        mode=mode,
        prompt=prompt,
        name=name,
        answers=local_project.get("answers") or {},
    )
    project.status = local_project.get("status") or "completed"
    project.brief_text = local_project.get("briefText") or local_project.get("brief_text")
    project.limits = local_project.get("limits") or []

    analysis = local_project.get("analysis")
    if analysis:
        facets = analysis if isinstance(analysis, list) else analysis.get("facets") or []
        questions = local_project.get("questions") or []
        if isinstance(analysis, dict):
            questions = analysis.get("questions") or questions
        row = PromptAnalysis(
            project_id=project.id,
            facets=facets,
            questions=questions,
            conflicts=[],
            assumptions=[],
        )
        db.add(row)

    concepts = local_project.get("concepts") or []
    for c in concepts:
        if not isinstance(c, dict):
            continue
        db.add(
            DesignConcept(
                project_id=project.id,
                name=c.get("name") or "Concept",
                role=c.get("role") or "",
                layout_key=c.get("l") or c.get("layout_key") or "clean",
                layout_desc=c.get("lay") or c.get("layout_desc") or "",
                type_desc=c.get("type") or c.get("type_desc") or "",
                palette=c.get("pal") or c.get("palette") or [],
                rationale=c.get("why") or c.get("rationale") or "",
                head=c.get("head") or "",
                secs=c.get("secs") or [],
                cta=c.get("cta") or "Get started",
                score=int(c.get("score") or 0),
            )
        )

    imported = 0
    for v in versions:
        doc = v.get("doc") or v.get("design_document")
        if not doc or not isinstance(doc, dict):
            continue
        direction = v.get("direction") or {}
        await save_version(
            db,
            project,
            doc,
            label=v.get("label") or "Migrated",
            concept_name=(direction.get("name") if isinstance(direction, dict) else None),
        )
        imported += 1

    if local_studio and isinstance(local_studio.get("D"), dict):
        await save_version(
            db,
            project,
            local_studio["D"],
            label="From Studio · migrated",
        )
        imported += 1

    await db.flush()
    return project, imported
