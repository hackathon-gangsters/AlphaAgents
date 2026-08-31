"""Detector control routes.

    GET    /detector/status          -- is it on, what is it watching, what has it seen
    POST   /detector/start           -- turn automatic scanning on
    POST   /detector/stop            -- turn automatic scanning off
    POST   /detector/scan            -- run one scan now, without waiting for the cron
    GET    /detector/events          -- recent detections
    DELETE /detector/cursors         -- forget watermarks, re-arming a cold start
    POST   /detector/routing/start   -- let detections start full-flow campaigns
    POST   /detector/routing/stop    -- stop starting campaigns; keep detecting
    GET    /detector/routings        -- recent routing decisions, skips included

Detection and routing are two independent switches.  Detection is cheap and safe
to leave on; every routed event runs a full campaign.  Both write a Redis flag
that the Inngest functions read when they wake, so neither needs a restart and
both survive one.  ``DETECTOR_ENABLED`` and ``ROUTER_ENABLED`` are only the boot
defaults, used until an operator decides.
"""

from __future__ import annotations

import logging
from datetime import date

import inngest
from fastapi import APIRouter, HTTPException, Query

from agent_runtime.api import deps
from agent_runtime.api.deps import inngest_client
from agent_runtime.api.detector.schemas import (
    CursorResetResponse,
    DetectorStatus,
    RoutingStatus,
    ScanResponse,
    SwitchResponse,
    WatchlistSummary,
)
from agent_runtime.constants import (
    DETECTOR_SCANS,
    EVENT_DETECTOR_SCAN_REQUESTED,
    SCAN_ALL,
)
from agent_runtime.detector.config import (
    CRON_EARNINGS,
    CRON_FILINGS,
    CRON_PRICE_VOLUME,
    DETECTOR_ENABLED_DEFAULT,
    ROUTER_ENABLED_DEFAULT,
    SEC_USER_AGENT,
    WATCHLIST_PATH,
    load_routing_limits,
    load_thresholds,
    load_watchlist,
    watched_filing_forms,
)
from agent_runtime.detector.models import DetectedEvent, EventKind, RoutingOutcome

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/detector", tags=["detector"])


def _watchlist_summary() -> WatchlistSummary:
    watchlist = load_watchlist()
    filing_items = watchlist.for_kind(EventKind.FILING_PUBLISHED)
    return WatchlistSummary(
        path=WATCHLIST_PATH,
        symbols=[item.symbol for item in watchlist.items],
        per_detector={
            kind.value: len(watchlist.for_kind(kind)) for kind in EventKind
        },
        # A filing-watched symbol with no pinned CIK still works — it is resolved
        # from the SEC ticker map — but surfacing it explains a slow first scan.
        missing_cik=[item.symbol for item in filing_items if not item.cik],
    )


async def _routing_status() -> RoutingStatus:
    state = deps.detector_state()
    limits = load_routing_limits()
    counts = await state.routing_counts(date.today().isoformat())
    return RoutingStatus(
        enabled=await state.is_routing_enabled(),
        enabled_default=ROUTER_ENABLED_DEFAULT,
        min_severity=limits.min_severity,
        max_jobs_per_day=limits.max_jobs_per_day,
        max_jobs_per_symbol_per_day=limits.max_jobs_per_symbol_per_day,
        jobs_today=counts["jobs_today"],
        recent_decisions=await state.recent_routings(limit=10),
    )


@router.get("/status", response_model=DetectorStatus)
async def detector_status() -> DetectorStatus:
    """Report both switches, the configuration, and what has happened so far."""
    state = deps.detector_state()
    thresholds = load_thresholds()
    return DetectorStatus(
        enabled=await state.is_enabled(),
        enabled_default=DETECTOR_ENABLED_DEFAULT,
        routing=await _routing_status(),
        schedules={
            "price_volume": CRON_PRICE_VOLUME,
            "earnings": CRON_EARNINGS,
            "filings": CRON_FILINGS,
        },
        thresholds={
            "price_sigma": thresholds.price_sigma,
            "price_floor_pct": thresholds.price_floor_pct,
            "volume_ratio": thresholds.volume_ratio,
            "volume_floor": float(thresholds.volume_floor),
            "lookback_sessions": float(thresholds.lookback_sessions),
        },
        watchlist=_watchlist_summary(),
        watched_forms=sorted(watched_filing_forms()),
        sec_user_agent_configured=bool(SEC_USER_AGENT),
        cursors=await state.all_cursors(),
        recent_events=await state.recent_events(limit=20),
    )


@router.post("/start", response_model=SwitchResponse)
async def start_detector() -> SwitchResponse:
    """Turn automatic scanning on.  Takes effect at the next scheduled scan."""
    await deps.detector_state().set_enabled(True)
    logger.info("event detector started")
    return SwitchResponse(
        enabled=True,
        detail=(
            "Automatic scanning is on. The first scan of each symbol seeds its "
            "cursor and emits nothing; detections begin on the scan after that."
        ),
    )


@router.post("/stop", response_model=SwitchResponse)
async def stop_detector() -> SwitchResponse:
    """Turn automatic scanning off.  Scheduled scans return immediately."""
    await deps.detector_state().set_enabled(False)
    logger.info("event detector stopped")
    return SwitchResponse(
        enabled=False,
        detail=(
            "Automatic scanning is off. Cursors are kept, so restarting resumes "
            "from the last processed session rather than replaying history."
        ),
    )


@router.post("/scan", response_model=ScanResponse, status_code=202)
async def request_scan(
    scan: str = Query(
        default=SCAN_ALL,
        description=f"Which scan to run: {', '.join(DETECTOR_SCANS)}, or 'all'.",
    ),
    force: bool = Query(
        default=False,
        description="Run even while automatic scanning is stopped.",
    ),
) -> ScanResponse:
    """Run a scan now instead of waiting for its cron.

    Fire-and-forget, like ``POST /jobs``: the Inngest function does the work and
    reports into the Inngest dashboard and ``GET /detector/events``.
    """
    requested = scan.strip().lower()
    if requested not in (*DETECTOR_SCANS, SCAN_ALL):
        raise HTTPException(
            status_code=422,
            detail=f"unknown scan {scan!r}; expected one of "
            f"{', '.join((*DETECTOR_SCANS, SCAN_ALL))}",
        )
    await inngest_client.send(
        inngest.Event(
            name=EVENT_DETECTOR_SCAN_REQUESTED,
            data={"scan": requested, "force": force},
        )
    )
    logger.info("on-demand detector scan requested: %s (force=%s)", requested, force)
    return ScanResponse(
        scan=requested,
        forced=force,
        detail=(
            "Scan requested. Watch progress at the Inngest dashboard and read "
            "results from GET /detector/events."
        ),
    )


@router.post("/routing/start", response_model=SwitchResponse)
async def start_routing() -> SwitchResponse:
    """Let detections start full-flow campaigns.

    This is the expensive switch: from here, a detected event submits a job that
    runs the Analyst, Research, and Validation teams.
    """
    await deps.detector_state().set_routing_enabled(True)
    logger.info("event detector routing started")
    limits = load_routing_limits()
    return SwitchResponse(
        enabled=True,
        detail=(
            f"Detections will now start full-flow campaigns, capped at "
            f"{limits.max_jobs_per_day}/day and "
            f"{limits.max_jobs_per_symbol_per_day}/symbol/day."
        ),
    )


@router.post("/routing/stop", response_model=SwitchResponse)
async def stop_routing() -> SwitchResponse:
    """Stop starting campaigns. Detection continues."""
    await deps.detector_state().set_routing_enabled(False)
    logger.info("event detector routing stopped")
    return SwitchResponse(
        enabled=False,
        detail=(
            "Detections no longer start campaigns. Detection itself continues, "
            "so events keep accumulating in GET /detector/events."
        ),
    )


@router.get("/routings", response_model=list[RoutingOutcome])
async def list_routings(limit: int = Query(default=50, ge=1, le=200)) -> list[RoutingOutcome]:
    """Return recent routing decisions, newest first.

    Skips are included: a run of ``capped`` decisions is the expected way to
    learn the budget stopped a busy day, rather than that detection broke.
    """
    return await deps.detector_state().recent_routings(limit=limit)


@router.get("/events", response_model=list[DetectedEvent])
async def list_events(limit: int = Query(default=50, ge=1, le=200)) -> list[DetectedEvent]:
    """Return the most recent detections, newest first."""
    return await deps.detector_state().recent_events(limit=limit)


@router.delete("/cursors", response_model=CursorResetResponse)
async def reset_cursors() -> CursorResetResponse:
    """Forget every watermark so the next scan cold-starts again.

    Useful when re-arming a demo.  The next scan per symbol seeds its cursor and
    emits nothing, so this resets state without replaying history as live events.
    """
    cleared = await deps.detector_state().clear_cursors()
    logger.info("cleared %d detector cursor(s)", cleared)
    return CursorResetResponse(
        cleared=cleared,
        detail=(
            "Watermarks cleared. The next scan of each symbol re-seeds its "
            "cursor and emits nothing."
        ),
    )
