"""Job contract for the agent runtime service.

These models are the single typed contract shared across the API, queue,
store and worker.  They are intentionally transport-agnostic (plain
Pydantic) so any backend (in-memory, Redis, or a future durable store)
can round-trip them via JSON.
"""

from __future__ import annotations

import time
import uuid
from enum import Enum

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    """Lifecycle states of a runtime job."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class WorkflowKind(str, Enum):
    """The workflow selected for a job.

    ``ANALYST`` remains the default so every existing API caller retains its
    current behavior.  Validation routing is added in Phase 7.
    """

    ANALYST = "analyst"
    VALIDATION = "validation"


class Message(BaseModel):
    """A single conversation turn passed to the agent."""

    role: str  # "user" | "assistant" | "system"
    content: str


class JobSpec(BaseModel):
    """The work request submitted to the runtime"""

    session_id: str
    message: str
    workflow_kind: WorkflowKind = WorkflowKind.ANALYST
    # prior conversation turns (empty for a fresh session)
    history: list[Message] = Field(default_factory=list)
    # selected skills to load; all skills are loaded if empty
    skills: list[str] = Field(default_factory=list)
    params: dict = Field(default_factory=dict)


class TraceEvent(BaseModel):
    """One unit of agent/subagent activity streamed to the admin panel.

    ``kind`` is one of: subagent_start, subagent_end, tool_call, tool_result,
    thought, text, done.  ``actor`` is "orchestrator" or a subagent name.
    """

    kind: str
    actor: str = "orchestrator"
    name: str | None = None  # tool / subagent name
    text: str | None = None
    ts: float = Field(default_factory=time.time)


class JobRecord(BaseModel):
    """The persisted state of a job as it moves through the pipeline."""

    job_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    spec: JobSpec
    status: JobStatus = JobStatus.QUEUED
    result: str | None = None
    error: str | None = None
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    def touch(self) -> None:
        """Refresh ``updated_at`` to now (called on every state change)."""
        self.updated_at = time.time()
