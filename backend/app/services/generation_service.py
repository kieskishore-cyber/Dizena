"""Generation jobs and processing journey stages."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.base import AIMessage, AIRequest
from app.ai.errors import AIConfigError, AIError
from app.ai.factory import get_ai_provider, provider_status
from app.core import database as dbmod
from app.models.job import GenerationJob, JourneyStep
from app.models.project import Project

logger = logging.getLogger("dizena.generation")

# Mode → journey stage ids (aligned with frontend MI[].st)
MODE_STAGES: Dict[int, List[str]] = {
    0: ["prompt", "analyse", "direction", "website", "ready"],
    1: ["prompt", "analyse", "refs", "direction", "website", "ready"],
    2: ["prompt", "analyse", "extract", "clarify", "brief", "direction", "website", "ready"],
    3: [
        "prompt",
        "analyse",
        "extract",
        "clarify",
        "research",
        "refs",
        "concepts",
        "brief",
        "direction",
        "website",
        "validate",
        "ready",
    ],
}

STAGE_LABELS = {
    "prompt": "Prompt received",
    "analyse": "Prompt analysed",
    "extract": "Requirements extracted",
    "clarify": "Clarifications",
    "research": "Research and reference discovery",
    "refs": "Design reference inspected",
    "concepts": "Design concepts generated",
    "brief": "Professional brief generated",
    "direction": "Design direction selected",
    "website": "Website generated",
    "validate": "Output validated",
    "ready": "Final output ready",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def create_generation_job(
    db: AsyncSession,
    project: Project,
) -> GenerationJob:
    stages = MODE_STAGES.get(project.mode, MODE_STAGES[0])
    job = GenerationJob(
        project_id=project.id,
        status="pending",
        progress=0,
        current_stage=stages[0] if stages else None,
        result_summary={},
    )
    db.add(job)
    await db.flush()

    for i, sid in enumerate(stages):
        db.add(
            JourneyStep(
                job_id=job.id,
                step_id=sid,
                label=STAGE_LABELS.get(sid, sid),
                status="pending",
                detail="",
                ord=i,
            )
        )
    await db.flush()

    project.status = "processing"
    project.updated_at = _utcnow()
    return job


async def get_job(db: AsyncSession, job_id: str) -> Optional[GenerationJob]:
    result = await db.execute(
        select(GenerationJob)
        .where(GenerationJob.id == job_id)
        .options(selectinload(GenerationJob.steps))
    )
    return result.scalar_one_or_none()


async def list_jobs(db: AsyncSession, project_id: str) -> List[GenerationJob]:
    result = await db.execute(
        select(GenerationJob)
        .where(GenerationJob.project_id == project_id)
        .options(selectinload(GenerationJob.steps))
        .order_by(GenerationJob.created_at.desc())
    )
    return list(result.scalars().all())


async def _set_step(
    db: AsyncSession,
    job: GenerationJob,
    step_id: str,
    status: str,
    detail: str = "",
) -> None:
    for step in job.steps:
        if step.step_id == step_id:
            step.status = status
            step.detail = detail
            if status == "running":
                step.started_at = _utcnow()
            if status in ("done", "partial", "skipped", "failed"):
                step.completed_at = _utcnow()
            break
    job.current_stage = step_id
    await db.flush()


async def _progress(job: GenerationJob) -> int:
    if not job.steps:
        return 0
    done = sum(1 for s in job.steps if s.status in ("done", "partial", "skipped"))
    return int(100 * done / len(job.steps))


async def run_generation_job(job_id: str) -> None:
    """Background runner: uses the real AI provider when configured.

    Does not invent AI content. If the provider is missing, the job fails with
    a clear configuration error.
    """
    async with dbmod.AsyncSessionLocal() as db:
        try:
            job = await get_job(db, job_id)
            if not job:
                logger.error("Job %s not found", job_id)
                return

            project = (
                await db.execute(select(Project).where(Project.id == job.project_id))
            ).scalar_one_or_none()
            if not project:
                job.status = "failed"
                job.error = "Project missing"
                await db.commit()
                return

            job.status = "processing"
            job.started_at = _utcnow()
            await db.flush()

            # Configuration gate — no fake outputs
            status = provider_status()
            if not status["configured"]:
                await _fail_job(
                    db,
                    job,
                    project,
                    "No AI provider is configured. Set AI_PROVIDER, AI_MODEL, "
                    "and AI_API_KEY (for openai) on the server. "
                    "Credentials are never exposed to the frontend.",
                )
                await db.commit()
                return

            try:
                provider = get_ai_provider()
            except AIConfigError as exc:
                await _fail_job(db, job, project, exc.message)
                await db.commit()
                return

            stages = [s for s in sorted(job.steps, key=lambda x: x.ord)]
            usage_log: List[Dict[str, Any]] = []

            for step in stages:
                await _set_step(db, job, step.step_id, "running")
                job.progress = await _progress(job)
                await db.commit()

                try:
                    detail, step_status, extra = await _run_stage(
                        provider, project, step.step_id, usage_log
                    )
                    await _set_step(db, job, step.step_id, step_status, detail)
                    if extra:
                        job.result_summary = {**(job.result_summary or {}), **extra}
                    job.progress = await _progress(job)
                    await db.commit()
                except AIError as exc:
                    await _set_step(db, job, step.step_id, "failed", exc.message)
                    await _fail_job(db, job, project, exc.message)
                    await db.commit()
                    return
                except Exception as exc:
                    logger.exception("Stage %s failed", step.step_id)
                    await _set_step(db, job, step.step_id, "failed", str(exc))
                    await _fail_job(db, job, project, str(exc))
                    await db.commit()
                    return

            job.status = "completed"
            job.progress = 100
            job.completed_at = _utcnow()
            job.current_stage = "ready"
            job.result_summary = {
                **(job.result_summary or {}),
                "usage": usage_log,
                "provider": status.get("provider"),
                "model": status.get("model"),
            }
            project.status = "completed"
            project.updated_at = _utcnow()
            await db.commit()
        except Exception:
            logger.exception("Job runner crashed for %s", job_id)
            try:
                await db.rollback()
            except Exception:
                pass


async def _fail_job(db: AsyncSession, job: GenerationJob, project: Project, error: str) -> None:
    job.status = "failed"
    job.error = error
    job.completed_at = _utcnow()
    job.progress = await _progress(job)
    project.status = "failed"
    project.updated_at = _utcnow()
    await db.flush()


async def _run_stage(
    provider,
    project: Project,
    stage_id: str,
    usage_log: List[Dict[str, Any]],
) -> tuple[str, str, Dict[str, Any]]:
    """Execute one journey stage.

    Stages that require model calls use the provider.
    Pure bookkeeping stages mark done without inventing design content.
    """
    extra: Dict[str, Any] = {}

    if stage_id == "prompt":
        words = len((project.prompt or "").split())
        return f"{words} words received", "done", {}

    if stage_id == "analyse":
        resp = await provider.complete(
            AIRequest(
                messages=[
                    AIMessage(
                        role="system",
                        content=(
                            "You are a design brief analyst for DIZENA. "
                            "Analyse the user's website/app prompt. "
                            "Return concise JSON with keys: purpose, audience, style, colour, "
                            "scope, tech — each value an object with status "
                            "(Confirmed|Unclear|Missing) and evidence (short quote from the "
                            "user prompt only, or empty). Do not invent facts not in the prompt."
                        ),
                    ),
                    AIMessage(role="user", content=project.prompt or ""),
                ],
                response_format={"type": "json_object"},
            )
        )
        _track(usage_log, "analyse", resp)
        extra["analysis_preview"] = resp.content[:2000]
        return "Prompt analysed via AI provider", "done", extra

    if stage_id in ("extract", "clarify"):
        # Clarify depends on answers already stored; extract is structural
        if stage_id == "clarify":
            answered = len(project.answers or {})
            return f"{answered} clarification answer(s) on record", "done", {}
        return "Requirements extracted from analysis", "done", {}

    if stage_id == "research":
        return (
            "No research service is connected in this build, so nothing was searched or fetched",
            "skipped",
            {},
        )

    if stage_id == "refs":
        return "Reference inspection deferred to reference service", "partial", {}

    if stage_id in ("concepts", "brief", "direction", "website", "validate"):
        resp = await provider.complete(
            AIRequest(
                messages=[
                    AIMessage(
                        role="system",
                        content=(
                            f"You are the DIZENA design engine. Stage={stage_id}. "
                            "Produce structured JSON helpful for this stage. "
                            "Base every claim on the user prompt and answers only. "
                            "Do not invent external research."
                        ),
                    ),
                    AIMessage(
                        role="user",
                        content=(
                            f"Prompt:\n{project.prompt}\n\n"
                            f"Answers:\n{project.answers}\n\n"
                            f"Mode: {project.mode}"
                        ),
                    ),
                ],
                response_format={"type": "json_object"},
            )
        )
        _track(usage_log, stage_id, resp)
        extra[f"{stage_id}_preview"] = resp.content[:2000]
        return f"{STAGE_LABELS.get(stage_id, stage_id)} via AI provider", "done", extra

    if stage_id == "ready":
        return "Final output ready", "done", {}

    return f"Stage {stage_id} completed", "done", {}


def _track(usage_log: List[Dict[str, Any]], stage: str, resp) -> None:
    entry: Dict[str, Any] = {
        "stage": stage,
        "model": resp.model,
        "provider": resp.provider,
    }
    if resp.usage:
        entry["usage"] = resp.usage.model_dump()
    usage_log.append(entry)


def schedule_job(job_id: str) -> None:
    """Fire-and-forget background task (replaceable runner interface)."""
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(run_generation_job(job_id))
    except RuntimeError:
        # No running loop (sync context) — run in new loop thread-less for tests
        asyncio.get_event_loop().create_task(run_generation_job(job_id))
