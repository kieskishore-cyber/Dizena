"""Project CRUD and localStorage migration."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_or_create_session, require_project_owner
from app.models.project import Project
from app.schemas.project import (
    MigrateRequest,
    MigrateResponse,
    ProjectCreate,
    ProjectListOut,
    ProjectOut,
    ProjectUpdate,
)
from app.services import project_service as ps

router = APIRouter(prefix="/projects", tags=["projects"])


def _out(p: Project) -> ProjectOut:
    return ProjectOut.model_validate(p)


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate,
    session=Depends(get_or_create_session),
    db: AsyncSession = Depends(get_db),
):
    project = await ps.create_project(
        db,
        session_id=session.id,
        mode=body.mode,
        prompt=body.prompt,
        name=body.name,
        answers=body.answers,
    )
    return _out(project)


@router.get("", response_model=ProjectListOut)
async def list_projects(
    session=Depends(get_or_create_session),
    db: AsyncSession = Depends(get_db),
):
    rows = await ps.list_projects(db, session.id)
    return ProjectListOut(projects=[_out(p) for p in rows], total=len(rows))


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project: Project = Depends(require_project_owner)):
    return _out(project)


@router.patch("/{project_id}", response_model=ProjectOut)
async def patch_project(
    body: ProjectUpdate,
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    data = body.model_dump(exclude_unset=True)
    project = await ps.update_project(db, project, data)
    return _out(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    await ps.delete_project(db, project)


@router.post(
    "/migrate",
    response_model=MigrateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import browser localStorage project",
    description=(
        "Imports dizena:project:v1 (and optional dizena:studio:v1) into PostgreSQL "
        "for the current guest session. Does not delete browser data — the client "
        "should keep localStorage until it confirms this response succeeded."
    ),
)
async def migrate_local(
    body: MigrateRequest,
    session=Depends(get_or_create_session),
    db: AsyncSession = Depends(get_db),
):
    if not body.local_project or not isinstance(body.local_project, dict):
        raise HTTPException(400, detail="local_project object is required")
    project, count = await ps.migrate_from_local(
        db, session.id, body.local_project, body.local_studio
    )
    return MigrateResponse(
        project=_out(project),
        versions_imported=count,
        message=(
            "Import succeeded. Keep dizena:project:v1 and dizena:studio:v1 in the "
            "browser until you choose to clear them. Server did not delete any browser data."
        ),
    )
