"""Response schemas for the detector control API."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from agent_runtime.detector.models import DetectedEvent, RoutingOutcome


class WatchlistSummary(BaseModel):
    """What the detector is currently watching."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    symbols: list[str]
    per_detector: dict[str, int]  # detector name -> symbols opted in
    missing_cik: list[str]  # filing-watched symbols with no pinned CIK


class RoutingStatus(BaseModel):
    """Whether detections start campaigns, and how much budget is left."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool
    enabled_default: bool  # the ROUTER_ENABLED boot value
    min_severity: float
    max_jobs_per_day: int
    max_jobs_per_symbol_per_day: int
    jobs_today: int
    recent_decisions: list[RoutingOutcome]


class DetectorStatus(BaseModel):
    """Everything needed to answer "is the detector on, and is it working?"."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool
    enabled_default: bool  # the DETECTOR_ENABLED boot value
    routing: RoutingStatus
    schedules: dict[str, str]  # scan name -> cron expression
    thresholds: dict[str, float]
    watchlist: WatchlistSummary
    watched_forms: list[str]
    sec_user_agent_configured: bool
    cursors: dict[str, dict]  # "<detector>:<symbol>" -> watermark
    recent_events: list[DetectedEvent]


class SwitchResponse(BaseModel):
    """The result of starting or stopping detection or routing."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool
    detail: str


class ScanResponse(BaseModel):
    """Acknowledgement that an on-demand scan was requested.

    Requesting a scan is fire-and-forget, exactly like ``POST /jobs``: the
    Inngest function runs it and the result shows up in the Inngest dashboard
    and in ``GET /detector/events``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    scan: str
    forced: bool
    detail: str


class CursorResetResponse(BaseModel):
    """The result of clearing detector watermarks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cleared: int = Field(ge=0)
    detail: str
