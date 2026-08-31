"""Job contract for the agent runtime service.

These models are the single typed contract shared across the API, queue,
store and worker.  They are intentionally transport-agnostic (plain
Pydantic) so any backend (in-memory, Redis, or a future durable store)
can round-trip them via JSON.
"""

from __future__ import annotations

import time
import uuid
from datetime import date
from enum import Enum
from typing import TYPE_CHECKING, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

if TYPE_CHECKING:
    from agent_runtime.workflow.research.models import (
        ResearchCampaignResult,
        ResearchJobRequest,
    )
    from agent_runtime.workflow.validation.models import FrozenHypothesis
    from agent_runtime.workflow.validation.results import ValidationRunResult


class JobStatus(str, Enum):
    """Lifecycle states of a runtime job."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class WorkflowKind(str, Enum):
    """The workflow selected for a job.

    ``ANALYST`` remains the default so every existing API caller retains its
    current behavior. Typed Validation and Research requests are explicit so
    conversation text can never become executable campaign input by accident.
    ``FULL`` is a competition-demo shortcut that joins the existing teams from
    one natural-language prompt.
    """

    ANALYST = "analyst"
    VALIDATION = "validation"
    RESEARCH = "research"
    FULL = "full"


class Message(BaseModel):
    """A single conversation turn passed to the agent."""

    role: str  # "user" | "assistant" | "system"
    content: str


class ValidationJobRequest(BaseModel):
    """Typed input for a validation job independent of conversation text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hypothesis: FrozenHypothesis
    as_of_date: date = Field(default_factory=date.today)

    @field_validator("as_of_date")
    @classmethod
    def as_of_date_must_not_be_future(cls, as_of_date: date) -> date:
        if as_of_date > date.today():
            raise ValueError("as_of_date cannot be in the future")
        return as_of_date

    @field_validator("hypothesis", mode="before")
    @classmethod
    def canonicalize_hypothesis_benchmark(cls, value: object) -> object:
        """Resolve aliases before freezing a direct Validation request."""
        from agent_runtime.backtest.symbols import YahooSymbolError, resolve_yahoo_symbol

        if hasattr(value, "model_dump"):
            payload = value.model_dump()  # type: ignore[union-attr]
        elif isinstance(value, dict):
            payload = dict(value)
        else:
            return value
        try:
            payload["benchmark"] = resolve_yahoo_symbol(payload.get("benchmark"))
        except YahooSymbolError as error:
            raise ValueError(str(error)) from error
        return payload


class JobSpec(BaseModel):
    """The work request submitted to the runtime"""

    session_id: str
    message: str
    workflow_kind: WorkflowKind = WorkflowKind.ANALYST
    validation_request: ValidationJobRequest | None = None
    research_request: ResearchJobRequest | None = None
    # prior conversation turns (empty for a fresh session)
    history: list[Message] = Field(default_factory=list)
    # selected skills to load; all skills are loaded if empty
    skills: list[str] = Field(default_factory=list)
    params: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def workflow_request_matches_kind(self) -> JobSpec:
        if self.workflow_kind is WorkflowKind.ANALYST:
            if self.validation_request is not None:
                # Retain the legacy validation error for existing API callers.
                raise ValueError("analyst jobs cannot include validation_request")
            if self.research_request is not None:
                raise ValueError("analyst jobs cannot include research_request")
            return self

        if self.workflow_kind is WorkflowKind.FULL:
            if self.validation_request is not None or self.research_request is not None:
                raise ValueError("full jobs cannot include typed validation or research requests")
            return self

        expected_requests = {
            WorkflowKind.VALIDATION: ("validation_request",),
            WorkflowKind.RESEARCH: ("research_request",),
        }[self.workflow_kind]
        supplied_requests = tuple(
            name
            for name, value in (
                ("validation_request", self.validation_request),
                ("research_request", self.research_request),
            )
            if value is not None
        )
        if supplied_requests != expected_requests:
            expected = ", ".join(expected_requests) or "no typed request"
            supplied = ", ".join(supplied_requests) or "no typed request"
            raise ValueError(
                f"{self.workflow_kind.value} jobs require exactly {expected}; "
                f"received {supplied}"
            )
        return self


class TraceEvent(BaseModel):
    """One unit of agent/subagent activity streamed to the admin panel.

    ``kind`` is one of: subagent_start, subagent_end, tool_call, tool_result,
    thought, text, artifact, workflow_stage, diagnostic, done. ``artifact``
    events carry a validated, versioned stage result in ``text``. ``diagnostic``
    events retain recovered operational details for the admin trace. ``actor`` is
    "orchestrator" or a subagent/workflow role name.
    """

    kind: str
    actor: str = "orchestrator"
    name: str | None = None  # tool / subagent name
    text: str | None = None
    # Direct-agent response attempt (one-based) when a backend streams text.
    attempt: int | None = Field(default=None, ge=1)
    # Validation hypothesis ID, used to attribute concurrent/replayed traces.
    execution_id: str | None = None
    ts: float = Field(default_factory=time.time)


class AnalystTextResult(BaseModel):
    """The legacy analyst response represented in the typed job envelope."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str


class AnalystBundleResult(BaseModel):
    """Structured analyst team output for the typed job result envelope."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    research_question: str
    analyst_reports: list[dict]
    evidence: list[dict]


class JobResultEnvelope(BaseModel):
    """Versioned, discriminated transport result for every workflow kind."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1"] = "1"
    kind: Literal["analyst_text", "analyst_bundle", "validation_run", "research_campaign"]
    payload: AnalystTextResult | AnalystBundleResult | ValidationRunResult | ResearchCampaignResult

    _PAYLOAD_TYPES: ClassVar[dict[str, type[BaseModel]]]

    @model_validator(mode="after")
    def payload_matches_kind(self) -> JobResultEnvelope:
        expected_type = self._PAYLOAD_TYPES[self.kind]
        if not isinstance(self.payload, expected_type):
            raise ValueError(f"{self.kind} result has an invalid payload")
        return self


class JobRecord(BaseModel):
    """The persisted state of a job as it moves through the pipeline."""

    job_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    spec: JobSpec
    status: JobStatus = JobStatus.QUEUED
    result: JobResultEnvelope | None = None
    error: str | None = None
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    @field_validator("result", mode="before")
    @classmethod
    def upgrade_legacy_analyst_text_result(cls, value: object) -> object:
        """Read persisted pre-envelope analyst results without losing text."""
        if isinstance(value, str):
            return JobResultEnvelope(
                kind="analyst_text",
                payload=AnalystTextResult(text=value),
            )
        return value

    def touch(self) -> None:
        """Refresh ``updated_at`` to now (called on every state change)."""
        self.updated_at = time.time()


# The validation package itself imports the runtime's tracing contracts.  Keep
# those imports at the bottom so both packages can retain strong Pydantic types
# without an import-time cycle.
from agent_runtime.workflow.research.models import (  # noqa: E402
    ResearchCampaignResult,
    ResearchJobRequest,
)
from agent_runtime.workflow.validation.models import FrozenHypothesis  # noqa: E402
from agent_runtime.workflow.validation.results import ValidationRunResult  # noqa: E402

JobResultEnvelope._PAYLOAD_TYPES = {
    "analyst_text": AnalystTextResult,
    "analyst_bundle": AnalystBundleResult,
    "validation_run": ValidationRunResult,
    "research_campaign": ResearchCampaignResult,
}
ValidationJobRequest.model_rebuild()
JobSpec.model_rebuild()
JobResultEnvelope.model_rebuild()
