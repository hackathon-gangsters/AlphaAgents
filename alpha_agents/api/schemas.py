from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class ChartPoint(BaseModel):
    label: str
    value: float


class Metric(BaseModel):
    label: str
    value: str


class TopMover(BaseModel):
    symbol: str
    returnPct: float


class ValidationTimelineEntry(BaseModel):
    label: str
    content: str | None = None


class DataExplorationPayload(BaseModel):
    message: str
    validationTimeline: list[ValidationTimelineEntry] | None = None
    metrics: list[Metric]
    priceTrend: list[ChartPoint]
    returnsDistribution: list[ChartPoint]
    volatilitySeries: list[ChartPoint]
    topMovers: list[TopMover]


class ArtifactType(str, Enum):
    DATA_EXPLORATION = "data_exploration"
    STRATEGY_PLAN = "strategy_plan"
    BACKTEST = "backtest"
    DIAGNOSTICS = "diagnostics"
    COMPARISON = "comparison"
    ADVISOR = "advisor"
    GENERAL = "general"
    POST_BACKTEST_ANALYSIS = "post_backtest_analysis"


class IntentClassification(BaseModel):
    intent: ArtifactType


class ArtifactData(BaseModel):
    type: ArtifactType
    payload: dict


class RunStrategyRequest(BaseModel):
    session_id: str
    entry_rule: str
    exit_rule: str
    generated_code: str
    start_date: str
    end_date: str
    symbols: list[str]
    max_positions: int = 10
    fill_timing: str = "next_day_open"
    trading_fee_pct: float = 0.001


class RunAnalysisRequest(BaseModel):
    session_id: str
    message: str


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    session_id: str
    message: str
    data: ArtifactData | None = None


class ChatResult(BaseModel):
    """Result from a single chat turn (internal, returned by the orchestrator)."""

    message: str
    intent: ArtifactType
    data: ArtifactData | None = None


# WebSocket streaming events
class StreamEventType(str, Enum):
    INTENT = "intent"
    TIMELINE = "timeline"
    TOOL_START = "tool_start"
    TOOL_END = "tool_end"
    TEXT_DELTA = "text_delta"
    ARTIFACT = "artifact"
    DONE = "done"
    ERROR = "error"
    STAGE_START = "stage_start"
    STAGE_END = "stage_end"
    THINKING = "thinking"


class StreamEvent(BaseModel):
    """Single flat event sent over the WebSocket."""

    type: StreamEventType
    payload: str
