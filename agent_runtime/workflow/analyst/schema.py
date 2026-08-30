"""Structured-output schemas for analyst agents."""

from __future__ import annotations

import pydantic
from pydantic import JsonValue


class EvidenceFinding(pydantic.BaseModel):
    """One analyst claim tied to a durable evidence identifier. evidence_id follows <analyst>_NN (e.g. news_01)."""

    evidence_id: str = pydantic.Field(min_length=1)
    claim: str = pydantic.Field(min_length=1)
    data: dict[str, JsonValue] = pydantic.Field(
        description=(
            "The decision-relevant values behind this claim (e.g. the specific "
            "figures read from a tool result), not a restatement of the claim text."
        )
    )


class AnalystReport(pydantic.BaseModel):
    """Structured payload every analyst emits. ``analyst``/``findings.claim``/``limitations``
    shapes match AnalystOutput in research/models.py for direct ResearchTeamInput handoff;
    ``findings.data`` is analyst-side only and is carried into the handoff via EvidenceRecord/
    ResearchEvidence instead, keyed by evidence_id."""

    analyst: str
    findings: list[EvidenceFinding] = pydantic.Field(default_factory=list)
    limitations: list[str] = pydantic.Field(default_factory=list)


class EvidenceRecord(pydantic.BaseModel):
    """One durable, id-addressable evidence record for the Evidence Store"""

    evidence_id: str = pydantic.Field(min_length=1)
    data: dict = pydantic.Field(default_factory=dict)


class AnalystTeamBundle(pydantic.BaseModel):
    """Structured Analyst Team output — Research Team handoff bundle."""

    research_question: str
    analyst_reports: list[AnalystReport]
    evidence: list[EvidenceRecord]


class AnalystSelection(pydantic.BaseModel):
    """Which analyst subagents one research question needs."""

    selected_analysts: list[str] = pydantic.Field(min_length=1)
    rationale: str = pydantic.Field(default="")
