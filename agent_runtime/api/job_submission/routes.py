"""Job submission routes.

    POST /jobs        -- persist a QUEUED JobRecord, send the submit event
    GET  /jobs/{id}   -- fetch the full JobRecord (status + result)

`POST /jobs` is fire-and-forget: it returns the ``job_id`` immediately; the
Inngest function updates the record as it runs, and the caller polls
``GET /jobs/{id}``.  State lives in the shared ``JobStore`` (from deps).
"""

from __future__ import annotations

import logging

import inngest
from fastapi import APIRouter, HTTPException
from sse_starlette.sse import EventSourceResponse

from agent_runtime.api import deps
from agent_runtime.api.deps import backend, inngest_client
from agent_runtime.api.job_submission.schemas import SubmitResponse
from agent_runtime.constants import EVENT_JOB_SUBMITTED
from agent_runtime.models import JobRecord, JobSpec, JobStatus, TraceEvent
from agent_runtime.workflow.analyst.schema import EvidenceRecord

logger = logging.getLogger(__name__)

router = APIRouter(tags=["jobs"])


@router.post("/jobs", response_model=SubmitResponse, status_code=201)
async def submit_job(spec: JobSpec) -> JobRecord:
    """Create a QUEUED job and hand it to Inngest via an event."""
    record = JobRecord(spec=spec, status=JobStatus.QUEUED)
    await backend.store.create(record)
    await inngest_client.send(
        inngest.Event(name=EVENT_JOB_SUBMITTED, data={"job_id": record.job_id})
    )
    logger.info("Submitted job %s (session=%s)", record.job_id, spec.session_id)
    return record


@router.get("/jobs", response_model=list[JobRecord])
async def list_jobs(limit: int = 50) -> list[JobRecord]:
    """Return the most recent jobs, newest first (admin panel list).

    Records are light now that the trace lives only in the Redis stream (SSE).
    """
    return await backend.store.list(limit)


@router.get("/jobs/{job_id}", response_model=JobRecord)
async def get_job(job_id: str) -> JobRecord:
    """Return the current state of a job, or 404 if unknown/expired."""
    record = await backend.store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="job not found")
    return record


@router.post("/internal/trace/{job_id}", status_code=204)
async def collect_trace(job_id: str, event: TraceEvent) -> None:
    """Collector: the sandbox posts one agent/subagent activity event here."""
    await deps.trace_store().append_event(job_id, event)


@router.post("/internal/evidence/{job_id}", status_code=204)
async def collect_evidence(job_id: str, record: EvidenceRecord) -> None:
    """Collector: the sandbox posts one EvidenceRecord here for the store."""
    await deps.evidence_store().save(job_id, record)


@router.get("/jobs/{job_id}/evidence", response_model=list[EvidenceRecord])
async def list_evidence(job_id: str) -> list[EvidenceRecord]:
    """Return every stored evidence record for a job (id-sorted)."""
    return await deps.evidence_store().get_all(job_id)


@router.get("/jobs/{job_id}/evidence/{evidence_id}", response_model=EvidenceRecord)
async def get_evidence(job_id: str, evidence_id: str) -> EvidenceRecord:
    """Return one evidence record by id, or 404 if unknown/expired."""
    record = await deps.evidence_store().get(job_id, evidence_id)
    if record is None:
        raise HTTPException(status_code=404, detail="evidence not found")
    return record


@router.get("/jobs/{job_id}/stream")
async def stream_trace(job_id: str) -> EventSourceResponse:
    """SSE: replay stored trace, then live-tail new events until ``done``."""

    async def _gen():
        async for ev in deps.trace_store().stream_events(job_id):
            yield {"data": ev.model_dump_json()}

    return EventSourceResponse(_gen())
