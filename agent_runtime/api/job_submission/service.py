"""Job submission seam.

One place builds a ``JobRecord`` and sends ``agent/job.submitted``.  Both
producers go through it — ``POST /jobs`` for a person, and the Event Detector's
router for a detected market event — so a detector-born job is created exactly
the way a typed one is, and neither path can drift from the other.
"""

from __future__ import annotations

import logging

import inngest

from agent_runtime.api.deps import backend, inngest_client
from agent_runtime.constants import EVENT_JOB_SUBMITTED
from agent_runtime.models import JobRecord, JobSpec, JobStatus

logger = logging.getLogger(__name__)


async def submit_spec(spec: JobSpec, *, source: str = "api") -> JobRecord:
    """Persist a QUEUED record and hand it to Inngest.

    Fire-and-forget: the record is returned immediately and the Inngest function
    updates it as it runs.

    Args:
        spec: the job to run.
        source: who submitted it, for the log line only.

    Returns:
        The created, queued record.
    """
    record = JobRecord(spec=spec, status=JobStatus.QUEUED)
    await backend.store.create(record)
    await inngest_client.send(
        inngest.Event(name=EVENT_JOB_SUBMITTED, data={"job_id": record.job_id})
    )
    logger.info(
        "Submitted job %s (session=%s, source=%s)", record.job_id, spec.session_id, source
    )
    return record
