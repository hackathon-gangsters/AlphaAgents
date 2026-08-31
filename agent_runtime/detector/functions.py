"""Inngest functions for the Event Detector.

Three scan functions, each with two triggers: its cron schedule, and the
operator-sent ``detector/scan.requested`` event that ``POST /detector/scan``
uses to run one on demand.  Plus ``route_detected_event``, the single consumer
of ``market/event.detected``, which turns a detection into a full-flow job.

The functions are registered unconditionally, and each checks the runtime
switch when it wakes.  Gating registration on ``DETECTOR_ENABLED`` instead would
mean starting and stopping the detector needed a restart and an Inngest re-sync;
gating execution means it is one API call.  The cost is that a disabled
detector still wakes on schedule to return ``{"status": "disabled"}``, which is
cheap and makes "it is off" visible in the Inngest dashboard rather than silent.

Detection and publication are separate durable steps.  A failed send is retried
against the memoized detection instead of re-running the scan.
"""

from __future__ import annotations

import logging
from datetime import date

import inngest

from agent_runtime.api import deps
from agent_runtime.api.job_submission.service import submit_spec
from agent_runtime.constants import (
    EVENT_DETECTOR_SCAN_REQUESTED,
    EVENT_MARKET_DETECTED,
    SCAN_ALL,
    SCAN_EARNINGS,
    SCAN_FILINGS,
    SCAN_PRICE_VOLUME,
)
from agent_runtime.detector.config import (
    CRON_EARNINGS,
    CRON_FILINGS,
    CRON_PRICE_VOLUME,
    load_routing_limits,
)
from agent_runtime.detector.models import DetectedEvent, RoutingOutcome, ScanSummary
from agent_runtime.detector.router import job_spec_for
from agent_runtime.detector.scans import SCAN_RUNNERS
from agent_runtime.inngest_client import inngest_client

logger = logging.getLogger(__name__)


def _requested_scan(ctx: inngest.Context) -> tuple[bool, str | None, bool]:
    """Read the manual-scan intent off the triggering event.

    Returns ``(is_manual, requested_scan, force)``.  A cron firing arrives as
    Inngest's own scheduled-timer event, so anything that is not our request
    event is automatic.
    """
    event = getattr(ctx, "event", None)
    if event is None or event.name != EVENT_DETECTOR_SCAN_REQUESTED:
        return False, None, False
    data = event.data or {}
    return True, data.get("scan"), bool(data.get("force"))


async def _execute(ctx: inngest.Context, scan: str) -> dict:
    """Run one scan, honoring the runtime switch, then publish what it found."""
    manual, requested, force = _requested_scan(ctx)
    if manual and requested not in (scan, SCAN_ALL):
        # Every scan function sees every request event; this one is not for us.
        return ScanSummary(scan=scan, status="not_requested").model_dump(mode="json")

    state = deps.detector_state()
    # `force` lets an operator test a scan without switching automatic scanning
    # on; without it, "stopped" means stopped for manual runs too.
    if not (manual and force) and not await state.is_enabled():
        return ScanSummary(scan=scan, status="disabled").model_dump(mode="json")

    async def _scan() -> dict:
        summary = await SCAN_RUNNERS[scan](deps.detector_state())
        return summary.model_dump(mode="json")

    payload = await ctx.step.run(f"detect-{scan}", _scan)

    detected = payload.get("events") or []
    if detected:
        await ctx.step.send_event(
            f"emit-{scan}",
            [
                inngest.Event(
                    name=EVENT_MARKET_DETECTED,
                    # Inngest deduplicates sends by id, which makes the derived
                    # event_id a third dedup layer at no cost.
                    id=event["event_id"],
                    data=event,
                )
                for event in detected
            ],
        )
        logger.info("detector %s emitted %d event(s)", scan, len(detected))
    return payload


@inngest_client.create_function(
    fn_id="detector-scan-price-volume",
    trigger=[
        inngest.TriggerCron(cron=CRON_PRICE_VOLUME),
        inngest.TriggerEvent(event=EVENT_DETECTOR_SCAN_REQUESTED),
    ],
    retries=1,
    # One scan at a time: overlapping runs would race on the same cursors.
    concurrency=[inngest.Concurrency(limit=1)],
)
async def scan_price_volume(ctx: inngest.Context) -> dict:
    """Detect large daily price moves and volume spikes."""
    return await _execute(ctx, SCAN_PRICE_VOLUME)


@inngest_client.create_function(
    fn_id="detector-scan-earnings",
    trigger=[
        inngest.TriggerCron(cron=CRON_EARNINGS),
        inngest.TriggerEvent(event=EVENT_DETECTOR_SCAN_REQUESTED),
    ],
    retries=1,
    concurrency=[inngest.Concurrency(limit=1)],
)
async def scan_earnings(ctx: inngest.Context) -> dict:
    """Detect newly reported quarterly earnings."""
    return await _execute(ctx, SCAN_EARNINGS)


@inngest_client.create_function(
    fn_id="detector-scan-filings",
    trigger=[
        inngest.TriggerCron(cron=CRON_FILINGS),
        inngest.TriggerEvent(event=EVENT_DETECTOR_SCAN_REQUESTED),
    ],
    retries=1,
    concurrency=[inngest.Concurrency(limit=1)],
)
async def scan_filings(ctx: inngest.Context) -> dict:
    """Detect newly published SEC filings."""
    return await _execute(ctx, SCAN_FILINGS)


# --- routing ----------------------------------------------------------------


async def _record(outcome: RoutingOutcome) -> dict:
    """Retain a routing decision and return it as the function's result."""
    await deps.detector_state().record_routing(outcome)
    logger.info(
        "routing %s for %s: %s%s",
        outcome.status,
        outcome.event_id,
        outcome.job_id or "-",
        f" ({outcome.reason})" if outcome.reason else "",
    )
    return outcome.model_dump(mode="json")


async def _route(ctx: inngest.Context) -> dict:
    """Turn one detected event into a full-flow job.

    Every exit path is recorded, including the skips: knowing the daily cap was
    reached is as useful as knowing a job started.
    """
    try:
        event = DetectedEvent.model_validate(ctx.event.data)
    except Exception as exc:  # noqa: BLE001 - a malformed event must not retry forever
        return await _record(
            RoutingOutcome(
                event_id=str((ctx.event.data or {}).get("event_id", "unknown")),
                symbol=str((ctx.event.data or {}).get("symbol", "unknown")),
                status="invalid_event",
                reason=f"{type(exc).__name__}: {exc}",
            )
        )

    state = deps.detector_state()
    if not await state.is_routing_enabled():
        return await _record(
            RoutingOutcome(
                event_id=event.event_id,
                symbol=event.symbol,
                status="routing_disabled",
                reason="routing is off; start it with POST /detector/routing/start",
            )
        )

    limits = load_routing_limits()
    if event.severity < limits.min_severity:
        return await _record(
            RoutingOutcome(
                event_id=event.event_id,
                symbol=event.symbol,
                status="below_severity",
                reason=f"severity {event.severity:.2f} < {limits.min_severity:.2f}",
            )
        )

    async def _claim_and_submit() -> dict:
        """Reserve budget and submit, as one durable step.

        Both live in the same memoized step so an Inngest retry cannot claim a
        second slot or start a second campaign for the same event.
        """
        denial = await deps.detector_state().claim_routing_slot(
            event.symbol,
            # The session the event belongs to: coalescing is per session.
            event_day=event.event_date.isoformat(),
            # Wall-clock today: the cap is about what is spent today.
            budget_day=date.today().isoformat(),
            max_per_symbol=limits.max_jobs_per_symbol_per_day,
            max_per_day=limits.max_jobs_per_day,
        )
        if denial is not None:
            return {"status": "capped", "reason": denial, "job_id": None}
        record = await submit_spec(job_spec_for(event), source="detector")
        return {"status": "submitted", "reason": None, "job_id": record.job_id}

    decision = await ctx.step.run(f"route-{event.event_id}", _claim_and_submit)
    return await _record(
        RoutingOutcome(
            event_id=event.event_id,
            symbol=event.symbol,
            status=decision["status"],
            job_id=decision["job_id"],
            reason=decision["reason"],
        )
    )


@inngest_client.create_function(
    fn_id="detector-route-event",
    trigger=inngest.TriggerEvent(event=EVENT_MARKET_DETECTED),
    retries=1,
    # Serialize routing so the budget counters cannot be raced, and so a
    # market-wide day cannot submit a burst wider than the sandbox pool.
    concurrency=[inngest.Concurrency(limit=1)],
)
async def route_detected_event(ctx: inngest.Context) -> dict:
    """Turn one detected event into a full-flow job."""
    return await _route(ctx)


functions = [scan_price_volume, scan_earnings, scan_filings, route_detected_event]
