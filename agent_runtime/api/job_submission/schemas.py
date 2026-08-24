"""Response schemas for the job submission API."""

from __future__ import annotations

from agent_runtime.models import JobRecord


class SubmitResponse(JobRecord):
    """Response for POST /jobs — the created record (id + queued status)."""
