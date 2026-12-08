"""HTML and ZIP export endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_project_owner
from app.models.project import Project
from app.services import export_service as ex
from app.services import version_service as vs

router = APIRouter(tags=["exports"])


async def _latest_version(db: AsyncSession, project: Project):
    if project.active_version_id:
        ver = await vs.get_version(db, project.id, project.active_version_id)
        if ver:
            return ver
    rows = await vs.list_versions(db, project.id)
    if not rows:
        raise HTTPException(404, detail="No saved design version to export")
    return rows[0]


@router.get("/projects/{project_id}/export/html")
async def export_html(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    ver = await _latest_version(db, project)
    data, warnings = ex.build_html_bytes(ver.design_document or {})
    name = (ver.design_document or {}).get("name") or project.name or "dizena-site"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:60]
    headers = {
        "Content-Disposition": f'attachment; filename="{safe}.html"',
        "X-DIZENA-Warnings": str(len(warnings)),
    }
    return Response(content=data, media_type="text/html; charset=utf-8", headers=headers)


@router.get("/projects/{project_id}/export/zip")
async def export_zip(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    ver = await _latest_version(db, project)
    data, meta = ex.build_zip_bytes(project, ver, ver.design_document or {})
    folder = meta["folder"]
    headers = {
        "Content-Disposition": f'attachment; filename="{folder}.zip"',
        "X-DIZENA-Warnings": str(len(meta["warnings"])),
    }
    return Response(content=data, media_type="application/zip", headers=headers)
