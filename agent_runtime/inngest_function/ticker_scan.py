"""Watchlist price-scan cron: fires the analyst team on threshold breaches"""

from __future__ import annotations

import asyncio
import logging
import time

import inngest

from agent_runtime.api import deps
from agent_runtime.api.deps import backend
from agent_runtime.constants import EVENT_JOB_SUBMITTED, WATCHLIST_COOLDOWN_SECONDS
from agent_runtime.inngest_client import inngest_client
from agent_runtime.models import JobRecord, JobSpec, JobStatus, WorkflowKind
from agent_runtime.watchlist_models import DEFAULT_THRESHOLD_PCT, WatchEntry
from agent_runtime.workflow.analyst.utils.market_tools import get_market_snapshot

logger = logging.getLogger(__name__)

# Cron schedule: scan every 15 minutes (UTC).
CRON = "*/15 * * * *"


@inngest_client.create_function(
    fn_id="scan-watchlist",
    trigger=inngest.TriggerCron(cron=CRON),
)
async def scan_watchlist(ctx: inngest.Context) -> dict:
    """Runs on the cron schedule; scans every watched ticker once."""
    return await ctx.step.run("scan-tickers", _scan_all)


def _in_cooldown(entry: WatchEntry, now: float | None = None) -> bool:
    """True if this ticker fired an analyst run within the cooldown window."""
    if not entry.last_triggered_at:
        return False
    now = time.time() if now is None else now
    return (now - entry.last_triggered_at) < WATCHLIST_COOLDOWN_SECONDS


async def _job_in_flight(entry: WatchEntry) -> bool:
    """True if this ticker's most recent auto-run is still queued/running."""
    if not entry.last_job_id:
        return False
    record = await backend.store.get(entry.last_job_id)
    return record is not None and record.status in (JobStatus.QUEUED, JobStatus.RUNNING)


async def _fire_analyst_job(entry: WatchEntry, change_pct: float) -> str:
    """Create a QUEUED analyst job for a breach and send the submit event."""
    record = JobRecord(
        spec=JobSpec(
            session_id=f"watchlist:{entry.symbol}",
            message=(
                f"{entry.symbol} moved {change_pct:+.1f}% versus its watch baseline. "
                f"Run the analyst team and report what is driving the move."
            ),
            workflow_kind=WorkflowKind.ANALYST,
        )
    )
    await backend.store.create(record)
    await inngest_client.send(
        inngest.Event(name=EVENT_JOB_SUBMITTED, data={"job_id": record.job_id})
    )
    logger.info(
        "watchlist scan: %s moved %+.1f%% -> analyst job %s",
        entry.symbol,
        change_pct,
        record.job_id,
    )
    return record.job_id


async def _scan_all() -> dict:
    """Scan every watched ticker; fire analyst runs on threshold breaches."""
    store = deps.watchlist_store()
    fired: list[str] = []

    for entry in await store.list():
        snapshot = await asyncio.to_thread(get_market_snapshot, entry.symbol)
        if snapshot.get("status") != "ok":
            logger.warning(
                "watchlist scan: no snapshot for %s: %s",
                entry.symbol,
                snapshot.get("error"),
            )
            continue

        snap = snapshot.get("snapshot", {})
        close = snap.get("close")
        if close is None:
            continue

        reference = entry.reference_price or close
        change_pct = (close / reference - 1) * 100 if reference else 0.0

        entry.last_close = close
        entry.last_change_pct = change_pct
        entry.last_daily_change_pct = snap.get("daily_change_pct")
        entry.last_checked_at = time.time()
        entry.threshold_pct = DEFAULT_THRESHOLD_PCT

        if (
            abs(change_pct) >= DEFAULT_THRESHOLD_PCT
            and not _in_cooldown(entry)
            and not await _job_in_flight(entry)
        ):
            entry.last_job_id = await _fire_analyst_job(entry, change_pct)
            entry.reference_price = close  # re-baseline from the fired price
            entry.last_triggered_at = time.time()
            fired.append(entry.symbol)

        await store.put(entry)

    return {"scanned": True, "fired": fired}
