"""Data models for post-backtest analysis.

AnalysisArtifact is the standardized output from every executor task.
NotebookBlock is the minimal renderable unit in the analysis notebook.
Report models define the structure for synthesis and conflict detection.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# AnalysisArtifact contract
# ---------------------------------------------------------------------------


class ClaimSupport(BaseModel):
    """A single piece of evidence backing a claim."""

    kind: Literal["scalar", "series", "table"]
    label: str
    value: float | str | None = None


class Claim(BaseModel):
    """An atomic, verifiable statement produced by an executor."""

    text: str
    support: list[ClaimSupport] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)


class ArtifactSummary(BaseModel):
    """Compact summary that the orchestrator is allowed to read.

    The orchestrator never sees raw data — only this summary.
    """

    summary_bullets: list[str] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)
    plausibility_flags: list[str] = Field(default_factory=list)


class TableOutputPreview(BaseModel):
    """Inline preview for a table output (first few rows)."""

    columns: list[str]
    rows: list[dict[str, Any]]


class ArtifactOutput(BaseModel):
    """A single output (table or chart) produced by an executor."""

    kind: Literal["table", "chart"]
    label: str
    dataRef: str | None = None
    chartRef: str | None = None
    chartType: str | None = None
    preview: TableOutputPreview | list[dict[str, Any]] | None = None


class ArtifactProvenance(BaseModel):
    """Tracks which tool calls produced this artifact."""

    tool_calls: list[str] = Field(default_factory=list)


class AnalysisArtifact(BaseModel):
    """Standardized output from every analysis executor task.

    Heavy data lives in the AnalysisStore (referenced by dataRef / chartRef).
    Only ``summary`` is read by the orchestrator.
    """

    artifact_id: str
    task_type: str
    title: str
    question: str
    summary: ArtifactSummary
    outputs: list[ArtifactOutput] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    provenance: ArtifactProvenance = Field(default_factory=ArtifactProvenance)


# ---------------------------------------------------------------------------
# Notebook block contract
# ---------------------------------------------------------------------------


class NotebookBlock(BaseModel):
    """Minimal renderable block in the analysis notebook.

    Block kinds match the current frontend contract:
    backtest | metric | table | chart | text | error.
    Planning steps are encoded as ``text`` blocks with explicit titles.
    """

    id: str
    kind: Literal["backtest", "metric", "table", "chart", "text", "error"]
    title: str
    dataRef: str | None = None
    content: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Report models
# ---------------------------------------------------------------------------


class ReportSection(BaseModel):
    """A section in the final report, referencing artifact IDs."""

    section: str
    artifact_ids: list[str] = Field(default_factory=list)


class ConflictEntry(BaseModel):
    """A directional conflict between artifact findings."""

    artifact_ids: list[str]
    description: str
    resolution: str


class ReportOutline(BaseModel):
    """Orchestrator-produced outline selecting artifacts for each section."""

    report_outline: list[ReportSection] = Field(default_factory=list)
    primary_charts: list[str] = Field(default_factory=list)
    primary_tables: list[str] = Field(default_factory=list)


class SynthesisSection(BaseModel):
    """A rendered section of the final report narrative."""

    title: str
    text: str


class AnalysisReport(BaseModel):
    """Final assembled report with synthesis narrative and traceability."""

    title: str
    sections: list[SynthesisSection] = Field(default_factory=list)
    conflicts: list[ConflictEntry] = Field(default_factory=list)
    artifacts_index: list[dict[str, Any]] = Field(default_factory=list)
