"""Agent workflow Inngest function.

``run_agent_workflow`` is triggered by the ``agent/job.submitted`` event.  Its
durable step calls ``execute_job`` (async).  The async ``JobStore`` is awaited
directly; the genuinely blocking calls (``resolve_skills`` filesystem scan and
``run_in_sandbox`` Docker SDK) are offloaded via ``asyncio.to_thread``.

``run_in_sandbox`` runs the workflow in a fresh per-job Docker container; the
store write-back keeps ``JobStore`` as the status/result record, so
``GET /jobs/{id}`` is unchanged.
"""

from __future__ import annotations

import asyncio
import logging

import inngest

from agent_runtime import trace as trace_mod
from agent_runtime.api import deps
from agent_runtime.api.deps import backend
from agent_runtime.config import SANDBOX_CONCURRENCY, worker_secrets
from agent_runtime.constants import EVENT_JOB_SUBMITTED
from agent_runtime.inngest_client import inngest_client
from agent_runtime.models import JobStatus, TraceEvent
from agent_runtime.sandbox_runner import run_in_sandbox
from agent_runtime.skills import resolve_skills

logger = logging.getLogger(__name__)

store = backend.store


@inngest_client.create_function(
    fn_id="run-agent-workflow",
    trigger=inngest.TriggerEvent(event=EVENT_JOB_SUBMITTED),
    retries=2,
    concurrency=[inngest.Concurrency(limit=SANDBOX_CONCURRENCY)],
)
async def run_agent_workflow(ctx: inngest.Context) -> dict:
    """Durably execute one submitted job."""
    job_id = ctx.event.data["job_id"]
    return await ctx.step.run("execute-workflow", execute_job, job_id, ctx.run_id)


async def execute_job(job_id: str, run_id: str = "") -> dict:
    """Load record → run workflow in a per-job sandbox → persist result.

    Async function; each blocking call is offloaded to a thread so the event
    loop is never blocked.
    """
    record = await store.get(job_id)
    if record is None:
        return {"job_id": job_id, "status": "missing"}

    record.status = JobStatus.RUNNING
    await store.save(record)

    try:
        skills = await asyncio.to_thread(resolve_skills, record.spec.skills)
        record.result = await asyncio.to_thread(
            run_in_sandbox, record.spec, skills, worker_secrets(), job_id, run_id
        )
        record.status = JobStatus.SUCCEEDED
    except Exception as exc:  # noqa: BLE001 - record any failure on the job
        record.error = f"{type(exc).__name__}: {exc}"
        record.status = JobStatus.FAILED

    await store.save(record)

    # Close any open SSE trace streams for this job (best-effort).
    try:
        await trace_mod.append_event(deps.trace_redis, job_id, TraceEvent(kind="done"))
    except Exception as exc:  # noqa: BLE001 - never fail the job on trace bookkeeping
        logger.warning("failed to emit 'done' trace event for job %s: %s", job_id, exc)

    return {"job_id": job_id, "status": record.status.value}


functions = [run_agent_workflow]
