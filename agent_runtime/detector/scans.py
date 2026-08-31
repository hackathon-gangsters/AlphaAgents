"""Scan orchestration: providers -> rules -> dedup -> emit.

One coroutine per scan.  These hold all the sequencing the Inngest functions in
``functions.py`` would otherwise carry, so a scan can be exercised end to end
with a fake provider — no Inngest server, no network.

A scan detects and records; it does not transport.  It returns the events it
claimed in ``ScanSummary.events`` and leaves publishing to its caller, so the
send can be its own durable step and be retried without re-running detection.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime

from agent_runtime.constants import SCAN_EARNINGS, SCAN_FILINGS, SCAN_PRICE_VOLUME
from agent_runtime.detector.config import (
    Thresholds,
    load_thresholds,
    load_watchlist,
    watched_filing_forms,
)
from agent_runtime.detector.detectors import (
    DetectionOutcome,
    detect_earnings_release,
    detect_filing_published,
    detect_price_move,
    detect_volume_spike,
)
from agent_runtime.detector.detectors.price_move import DETECTOR_NAME as PRICE_MOVE_NAME
from agent_runtime.detector.detectors.volume_spike import (
    DETECTOR_NAME as VOLUME_SPIKE_NAME,
)
from agent_runtime.detector.models import (
    DetectedEvent,
    EventKind,
    ScanSummary,
    WatchItem,
    Watchlist,
)
from agent_runtime.detector.providers import bars as bars_provider
from agent_runtime.detector.providers import earnings as earnings_provider
from agent_runtime.detector.providers import edgar as edgar_provider
from agent_runtime.detector.state import DetectorState

logger = logging.getLogger(__name__)


async def _claim(
    state: DetectorState, candidates: Sequence[DetectedEvent]
) -> list[DetectedEvent]:
    """Claim each event id and return the ones this scan won.

    ``mark_fired`` is an atomic check-and-set, so two overlapping scans cannot
    both publish the same detection even though both computed it.
    """
    fresh = [event for event in candidates if await state.mark_fired(event.event_id)]
    # Highest severity first: a future router will want to rank before acting,
    # and it costs nothing to hand it an ordered list.
    fresh.sort(key=lambda event: event.severity, reverse=True)
    for event in fresh:
        await state.record_event(event)
    return fresh


async def _apply(
    state: DetectorState,
    detector: str,
    symbol: str,
    outcome: DetectionOutcome,
) -> None:
    """Persist a rule's new watermark, if it produced one."""
    if outcome.cursor is not None:
        await state.set_cursor(detector, symbol, outcome.cursor)


def _resolve_watchlist(watchlist: Watchlist | None) -> Watchlist:
    return watchlist if watchlist is not None else load_watchlist()


async def run_price_volume_scan(
    state: DetectorState,
    *,
    watchlist: Watchlist | None = None,
    thresholds: Thresholds | None = None,
    observed_at: datetime | None = None,
    fetch=bars_provider.fetch_daily_bars,
) -> ScanSummary:
    """Scan the watchlist for large price moves and volume spikes.

    Both rules read the same batched bar pull, so this is one provider request
    for the whole watchlist regardless of its size.
    """
    resolved = _resolve_watchlist(watchlist)
    limits = thresholds or load_thresholds()
    now = observed_at or datetime.now(UTC)

    price_items = resolved.for_kind(EventKind.PRICE_MOVE)
    volume_items = resolved.for_kind(EventKind.VOLUME_SPIKE)
    symbols = sorted({item.symbol for item in (*price_items, *volume_items)})
    summary = ScanSummary(scan=SCAN_PRICE_VOLUME, status="completed")
    if not symbols:
        summary.status = "empty_watchlist"
        return summary

    wants_price = {item.symbol for item in price_items}
    wants_volume = {item.symbol for item in volume_items}

    frames, errors = await asyncio.to_thread(
        fetch, symbols, min_sessions=limits.lookback_sessions + 2
    )
    summary.errors.update(errors)
    summary.symbols_checked = len(frames)

    candidates: list[DetectedEvent] = []
    for symbol, frame in frames.items():
        rules = []
        if symbol in wants_price:
            rules.append((PRICE_MOVE_NAME, detect_price_move))
        if symbol in wants_volume:
            rules.append((VOLUME_SPIKE_NAME, detect_volume_spike))
        for name, rule in rules:
            try:
                cursor = await state.get_cursor(name, symbol)
                outcome = rule(symbol, frame, cursor, limits, now)
            except Exception as exc:  # noqa: BLE001 - one bad symbol must not end the scan
                logger.exception("%s failed for %s", name, symbol)
                summary.errors[f"{symbol}/{name}"] = f"{type(exc).__name__}: {exc}"
                continue
            await _apply(state, name, symbol, outcome)
            summary.cold_starts += int(outcome.cold_start)
            candidates.extend(outcome.events)

    summary.detected = len(candidates)
    summary.events = await _claim(state, candidates)
    summary.emitted = len(summary.events)
    return summary


async def run_earnings_scan(
    state: DetectorState,
    *,
    watchlist: Watchlist | None = None,
    observed_at: datetime | None = None,
    fetch=earnings_provider.fetch_earnings,
) -> ScanSummary:
    """Scan the watchlist for quarters whose reported EPS has newly appeared."""
    resolved = _resolve_watchlist(watchlist)
    now = observed_at or datetime.now(UTC)
    items = resolved.for_kind(EventKind.EARNINGS_RELEASE)

    summary = ScanSummary(scan=SCAN_EARNINGS, status="completed")
    if not items:
        summary.status = "empty_watchlist"
        return summary

    detector = EventKind.EARNINGS_RELEASE.value
    candidates: list[DetectedEvent] = []
    for item in items:
        rows, error = await asyncio.to_thread(fetch, item.symbol)
        if error:
            # Leave the cursor untouched so the next scan re-reads this window.
            summary.errors[item.symbol] = error
            continue
        summary.symbols_checked += 1
        try:
            cursor = await state.get_cursor(detector, item.symbol)
            outcome = detect_earnings_release(item.symbol, rows, cursor, now)
        except Exception as exc:  # noqa: BLE001 - one bad symbol must not end the scan
            logger.exception("earnings rule failed for %s", item.symbol)
            summary.errors[item.symbol] = f"{type(exc).__name__}: {exc}"
            continue
        await _apply(state, detector, item.symbol, outcome)
        summary.cold_starts += int(outcome.cold_start)
        candidates.extend(outcome.events)

    summary.detected = len(candidates)
    summary.events = await _claim(state, candidates)
    summary.emitted = len(summary.events)
    return summary


def _cik_for(item: WatchItem) -> str | None:
    """The pinned CIK, or one resolved from the SEC ticker map."""
    return item.cik or edgar_provider.resolve_cik(item.symbol)


async def run_filings_scan(
    state: DetectorState,
    *,
    watchlist: Watchlist | None = None,
    observed_at: datetime | None = None,
    fetch=edgar_provider.fetch_filings,
    resolve_cik=_cik_for,
) -> ScanSummary:
    """Scan the watchlist for newly published SEC filings."""
    resolved = _resolve_watchlist(watchlist)
    now = observed_at or datetime.now(UTC)
    items = resolved.for_kind(EventKind.FILING_PUBLISHED)

    summary = ScanSummary(scan=SCAN_FILINGS, status="completed")
    if not items:
        summary.status = "empty_watchlist"
        return summary

    forms = watched_filing_forms()
    detector = EventKind.FILING_PUBLISHED.value
    candidates: list[DetectedEvent] = []
    for item in items:
        cik = await asyncio.to_thread(resolve_cik, item)
        if not cik:
            summary.errors[item.symbol] = "no CIK: pin one in the watchlist"
            continue
        filings, error = await asyncio.to_thread(fetch, cik, forms=forms)
        if error:
            summary.errors[item.symbol] = error
            continue
        summary.symbols_checked += 1
        try:
            cursor = await state.get_cursor(detector, item.symbol)
            outcome = detect_filing_published(item.symbol, filings, cursor, now)
        except Exception as exc:  # noqa: BLE001 - one bad symbol must not end the scan
            logger.exception("filing rule failed for %s", item.symbol)
            summary.errors[item.symbol] = f"{type(exc).__name__}: {exc}"
            continue
        await _apply(state, detector, item.symbol, outcome)
        summary.cold_starts += int(outcome.cold_start)
        candidates.extend(outcome.events)

    summary.detected = len(candidates)
    summary.events = await _claim(state, candidates)
    summary.emitted = len(summary.events)
    return summary


SCAN_RUNNERS: dict[str, Callable[..., Awaitable[ScanSummary]]] = {
    SCAN_PRICE_VOLUME: run_price_volume_scan,
    SCAN_EARNINGS: run_earnings_scan,
    SCAN_FILINGS: run_filings_scan,
}
