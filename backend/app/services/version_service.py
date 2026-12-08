"""Design version persistence, restore, and active-version management."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project
from app.models.version import DesignVersion
from app.schemas.design import DesignDocument


def _utcnow():
    return datetime.now(timezone.utc)


async def list_versions(db: AsyncSession, project_id: str) -> List[DesignVersion]:
    result = await db.execute(
        select(DesignVersion)
        .where(DesignVersion.project_id == project_id)
        .order_by(DesignVersion.version_number.desc())
    )
    return list(result.scalars().all())


async def get_version(
    db: AsyncSession, project_id: str, version_id: str
) -> Optional[DesignVersion]:
    result = await db.execute(
        select(DesignVersion).where(
            DesignVersion.id == version_id,
            DesignVersion.project_id == project_id,
        )
    )
    return result.scalar_one_or_none()


async def next_version_number(db: AsyncSession, project_id: str) -> int:
    rows = await list_versions(db, project_id)
    if not rows:
        return 1
    return max(v.version_number for v in rows) + 1


async def create_version(
    db: AsyncSession,
    project: Project,
    design_document: Dict[str, Any],
    *,
    label: str,
    concept_id: Optional[str] = None,
    concept_name: Optional[str] = None,
    set_active: bool = True,
) -> DesignVersion:
    # Validate contract
    doc = DesignDocument.model_validate(design_document)
    payload = doc.model_dump()

    if set_active:
        existing = await list_versions(db, project.id)
        for v in existing:
            if v.is_current:
                v.is_current = False

    version = DesignVersion(
        project_id=project.id,
        version_number=await next_version_number(db, project.id),
        label=label[:300],
        concept_id=concept_id,
        concept_name=concept_name,
        design_document=payload,
        is_current=set_active,
    )
    db.add(version)
    await db.flush()
    if set_active:
        project.active_version_id = version.id
        project.updated_at = _utcnow()
    return version


async def update_version_design(
    db: AsyncSession,
    project: Project,
    version: DesignVersion,
    design_document: Dict[str, Any],
    *,
    create_new_version: bool = False,
    label: Optional[str] = None,
) -> DesignVersion:
    """Update design in place or snapshot as a new version.

    Browser undo/redo stays client-side; server versions are explicit save points.
    """
    doc = DesignDocument.model_validate(design_document)
    payload = doc.model_dump()

    if create_new_version:
        return await create_version(
            db,
            project,
            payload,
            label=label or f"Edited · v{version.version_number + 1}",
            concept_id=version.concept_id,
            concept_name=version.concept_name,
            set_active=True,
        )

    version.design_document = payload
    if label:
        version.label = label[:300]
    project.updated_at = _utcnow()
    if project.active_version_id != version.id:
        # Editing a non-active version does not auto-switch unless requested
        pass
    else:
        version.is_current = True
    await db.flush()
    return version


async def restore_version(
    db: AsyncSession,
    project: Project,
    version: DesignVersion,
) -> DesignVersion:
    """Restore a prior version by creating a new current snapshot of its document.

    History is preserved: the restored content becomes a new version number
    so the original entry remains available.
    """
    snapshot = dict(version.design_document or {})
    restored = await create_version(
        db,
        project,
        snapshot,
        label=f"Restored from v{version.version_number} · {version.label}"[:300],
        concept_id=version.concept_id,
        concept_name=version.concept_name,
        set_active=True,
    )
    return restored
