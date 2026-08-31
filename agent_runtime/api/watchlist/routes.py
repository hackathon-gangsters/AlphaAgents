"""Watchlist routes — manage the shared list of price-watched tickers.

    GET    /watchlist              -- list every watched ticker (symbol-sorted)
    POST   /watchlist              -- add/replace a ticker at the fixed trigger
    DELETE /watchlist/{symbol}     -- stop watching a ticker

``POST`` seeds ``reference_price`` from a live market snapshot so the very first
scan compares against the price at add-time.  The list is shared (no per-user
scoping) and lives in one Redis hash via ``WatchlistStore``.
"""

from __future__ import annotations

import asyncio
import logging

import inngest
from fastapi import APIRouter, HTTPException

from agent_runtime.api import deps
from agent_runtime.api.deps import backend, inngest_client
from agent_runtime.constants import EVENT_JOB_SUBMITTED
from agent_runtime.models import JobRecord, JobSpec, JobStatus, WorkflowKind
from agent_runtime.watchlist_models import (
    DEFAULT_THRESHOLD_PCT,
    AddTickerRequest,
    WatchEntry,
)
from agent_runtime.workflow.analyst.utils.market_tools import get_market_snapshot

logger = logging.getLogger(__name__)

router = APIRouter(tags=["watchlist"])


@router.get("/watchlist", response_model=list[WatchEntry])
async def list_watchlist() -> list[WatchEntry]:
    """Return every watched ticker, newest price bookkeeping included."""
    return await deps.watchlist_store().list()


@router.post("/watchlist", response_model=WatchEntry, status_code=201)
async def add_ticker(req: AddTickerRequest) -> WatchEntry:
    """Add (or replace) a watched ticker, seeding its price baseline.

    ``threshold_pct`` is accepted only so older clients continue to work. All
    entries use the fixed trigger defined by ``DEFAULT_THRESHOLD_PCT``.
    """
    try:
        entry = WatchEntry(symbol=req.symbol, threshold_pct=DEFAULT_THRESHOLD_PCT)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    snapshot = await asyncio.to_thread(get_market_snapshot, entry.symbol)
    if snapshot.get("status") == "ok":
        snap = snapshot.get("snapshot", {})
        close = snap.get("close")
        entry.reference_price = close
        entry.last_close = close
        entry.last_change_pct = 0.0
        entry.last_daily_change_pct = snap.get("daily_change_pct")
    else:
        logger.warning(
            "watchlist add: no snapshot for %s: %s",
            entry.symbol,
            snapshot.get("error"),
        )

    await deps.watchlist_store().put(entry)
    return entry


@router.delete("/watchlist/{symbol}", status_code=204)
async def remove_ticker(symbol: str) -> None:
    """Stop watching a ticker, or 404 if it was not on the list."""
    removed = await deps.watchlist_store().delete(symbol)
    if not removed:
        raise HTTPException(status_code=404, detail="ticker not on watchlist")


@router.post("/watchlist/{symbol}/run", response_model=WatchEntry, status_code=201)
async def run_analyst(symbol: str) -> WatchEntry:
    """Start an analyst run for a watched ticker on demand (ignores threshold)"""
    store = deps.watchlist_store()
    entry = await store.get(symbol)
    if entry is None:
        raise HTTPException(status_code=404, detail="ticker not on watchlist")

    if entry.last_job_id:
        existing = await backend.store.get(entry.last_job_id)
        if existing is not None and existing.status in (
            JobStatus.QUEUED,
            JobStatus.RUNNING,
        ):
            raise HTTPException(
                status_code=409, detail="an analyst run is already in progress"
            )

    record = JobRecord(
        spec=JobSpec(
            session_id=f"watchlist:{entry.symbol}",
            message=f"Run the analyst team and report what is driving the current price of {entry.symbol}.",
            workflow_kind=WorkflowKind.ANALYST,
        ),
        status=JobStatus.QUEUED,
    )
    await backend.store.create(record)
    await inngest_client.send(
        inngest.Event(name=EVENT_JOB_SUBMITTED, data={"job_id": record.job_id})
    )

    entry.last_job_id = record.job_id
    await store.put(entry)
    logger.info(
        "watchlist manual run: %s -> analyst job %s", entry.symbol, record.job_id
    )
    return entry
