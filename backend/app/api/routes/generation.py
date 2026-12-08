"""Generation job endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.factory import provider_status
from app.core.database import get_db
from app.core.security import get_or_create_session, require_project_owner
from app.models.job import GenerationJob
from app.models.project import Project
from app.schemas.job import GenerationCreateOut, GenerationJobOut, JobListOut, JourneyStepOut
from app.services import generation_service as gs

router = APIRouter(tags=["generations"])


def _job_out(job: GenerationJob) -> GenerationJobOut:
    steps = sorted(job.steps or [], key=lambda s: s.ord)
    return GenerationJobOut(
        id=job.id,
        project_id=job.project_id,
        status=job.status,
        progress=job.progress,
        current_stage=job.current_stage,
        error=job.error,
        result_summary=job.result_summary or {},
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
        steps=[
            JourneyStepOut(
                step_id=s.step_id,
                label=s.label,
                status=s.status,
                detail=s.detail or "",
                ord=s.ord,
                started_at=s.started_at,
                completed_at=s.completed_at,
            )
            for s in steps
        ],
    )


@router.post(
    "/projects/{project_id}/generations",
    response_model=GenerationCreateOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_generation(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    if not (project.prompt or "").strip():
        raise HTTPException(400, detail="Project has no prompt")

    status_info = provider_status()
    if not status_info["configured"]:
        # Still create a failed-path job so the UI can show journey error honestly
        job = await gs.create_generation_job(db, project)
        await db.flush()
        # Schedule runner which will mark failed with config error
        await db.commit()
        gs.schedule_job(job.id)
        # Reload with steps
        job = await gs.get_job(db, job.id)
        return GenerationCreateOut(
            job=_job_out(job),
            message=(
                "Generation accepted but no AI provider is configured on the server. "
                "Set AI_PROVIDER, AI_MODEL, and AI_API_KEY (for openai). "
                "Credentials are never sent to the browser."
            ),
        )

    job = await gs.create_generation_job(db, project)
    await db.commit()
    gs.schedule_job(job.id)
    job = await gs.get_job(db, job.id)
    return GenerationCreateOut(
        job=_job_out(job),
        message="Generation job accepted",
    )


@router.get("/jobs/{job_id}", response_model=GenerationJobOut)
async def get_job(
    job_id: str,
    session=Depends(get_or_create_session),
    db: AsyncSession = Depends(get_db),
):
    job = await gs.get_job(db, job_id)
    if not job:
        raise HTTPException(404, detail="Job not found")
    # Ownership via project
    result = await db.get(Project, job.project_id)
    if not result or result.session_id != session.id:
        raise HTTPException(403, detail="Not your job")
    return _job_out(job)


@router.get("/projects/{project_id}/generations", response_model=JobListOut)
async def list_generations(
    project: Project = Depends(require_project_owner),
    db: AsyncSession = Depends(get_db),
):
    jobs = await gs.list_jobs(db, project.id)
    return JobListOut(jobs=[_job_out(j) for j in jobs], total=len(jobs))
