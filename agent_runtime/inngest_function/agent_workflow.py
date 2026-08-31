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

_DURABLE_RETRY_COUNT = 2
_RETRYABLE_AGENT_FAILURE_MARKERS = (
    "AgentInvocationError",
    "AntigravityConnectionError",
    "APIConnectionError",
    "ChunkedEncodingError",
    "ConnectionResetError",
    "RemoteProtocolError",
    "Response ended prematurely",
)


@inngest_client.create_function(
    fn_id="run-agent-workflow",
    trigger=inngest.TriggerEvent(event=EVENT_JOB_SUBMITTED),
    retries=_DURABLE_RETRY_COUNT,
    concurrency=[inngest.Concurrency(limit=SANDBOX_CONCURRENCY)],
)
async def run_agent_workflow(ctx: inngest.Context) -> dict:
    """Durably execute one submitted job."""
    job_id = ctx.event.data["job_id"]
    return await ctx.step.run(
        "execute-workflow", execute_job, job_id, ctx.run_id, ctx.attempt
    )


async def execute_job(job_id: str, run_id: str = "", durable_attempt: int = 0) -> dict:
    """Load record → run workflow in a per-job sandbox → persist result.

    Async function; each blocking call is offloaded to a thread so the event
    loop is never blocked.
    """
    record = await store.get(job_id)
    if record is None:
        return {"job_id": job_id, "status": "missing"}

    record.status = JobStatus.RUNNING
    record.error = None
    await store.save(record)

    try:
        skills = await asyncio.to_thread(resolve_skills, record.spec.skills)
        record.result = await asyncio.to_thread(
            run_in_sandbox, record.spec, skills, worker_secrets(), job_id, run_id
        )
        record.status = JobStatus.SUCCEEDED
    except Exception as exc:  # noqa: BLE001 - classify the sandbox boundary.
        record.error = f"{type(exc).__name__}: {exc}"
        if _is_retryable_agent_failure(exc) and durable_attempt < _DURABLE_RETRY_COUNT:
            await store.save(record)
            await _emit_retry_diagnostic(job_id, durable_attempt, record.error)
            raise
        record.status = JobStatus.FAILED

    await store.save(record)

    # Close any open SSE trace streams for this job (best-effort).
    try:
        await deps.trace_store().append_event(job_id, TraceEvent(kind="done"))
    except Exception as exc:  # noqa: BLE001 - never fail the job on trace bookkeeping
        logger.warning("failed to emit 'done' trace event for job %s: %s", job_id, exc)

    return {"job_id": job_id, "status": record.status.value}


def _is_retryable_agent_failure(exc: Exception) -> bool:
    """Recognize transient provider failures preserved by the sandbox boundary."""
    detail = f"{type(exc).__name__}: {exc}"
    return any(marker in detail for marker in _RETRYABLE_AGENT_FAILURE_MARKERS)


async def _emit_retry_diagnostic(
    job_id: str, durable_attempt: int, error: str
) -> None:
    """Record a recoverable failure without closing the job's trace stream."""
    try:
        await deps.trace_store().append_event(
            job_id,
            TraceEvent(
                kind="diagnostic",
                actor="runtime",
                name="durable_retry",
                text=(
                    "Transient agent/provider failure on durable attempt "
                    f"{durable_attempt + 1}/{_DURABLE_RETRY_COUNT + 1}; "
                    f"Inngest will retry: {error}"
                ),
            ),
        )
    except Exception as trace_exc:  # noqa: BLE001 - retry must still proceed.
        logger.warning(
            "failed to emit retry diagnostic for job %s: %s", job_id, trace_exc
        )


functions = [run_agent_workflow]
