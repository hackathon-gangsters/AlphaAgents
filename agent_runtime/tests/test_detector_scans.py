"""Tests for scan orchestration.

The scans are exercised with injected fake providers, so these cover the
sequencing that actually matters operationally — dedup across repeated scans,
cold-start silence, and the rule that a failed fetch must not advance a
cursor — without an Inngest server or a network call.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import fakeredis
import numpy as np
import pandas as pd
import pytest

from agent_runtime.detector.models import EventKind, WatchItem, Watchlist
from agent_runtime.detector.providers.earnings import EarningsRow
from agent_runtime.detector.providers.edgar import Filing
from agent_runtime.detector.scans import (
    run_earnings_scan,
    run_filings_scan,
    run_price_volume_scan,
)
from agent_runtime.detector.state import DetectorState

NOW = datetime(2026, 8, 28, 21, 30, tzinfo=UTC)


@pytest.fixture
def state() -> DetectorState:
    return DetectorState(fakeredis.FakeAsyncRedis())


def _shock_frame(final_return: float = -0.10, final_volume: float = 5_000_000):
    index = pd.bdate_range(end="2026-08-28", periods=40)
    steps = np.array([0.001 * (1 if i % 2 else -1) for i in range(40)])
    steps[-1] = final_return
    volumes = np.full(40, 1_000_000.0)
    volumes[-1] = final_volume
    return pd.DataFrame(
        {"Close": 100.0 * np.cumprod(1 + steps), "Volume": volumes}, index=index
    )


def _bars_fetch(frames=None, errors=None):
    def fetch(symbols, **kwargs):
        return dict(frames or {}), dict(errors or {})

    return fetch


AAPL_ONLY = Watchlist(items=(WatchItem(symbol="AAPL"),))


# --- price / volume ---------------------------------------------------------


async def test_price_volume_first_scan_is_silent_then_detects(state):
    """Cold start seeds cursors; the same shock only fires on the next scan."""
    fetch = _bars_fetch({"AAPL": _shock_frame()})

    first = await run_price_volume_scan(
        state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=fetch
    )
    assert first.detected == 0
    assert first.cold_starts == 2  # one per rule

    # A later session, now that the watermarks exist.
    later = _shock_frame()
    later.index = pd.bdate_range(end="2026-08-31", periods=40)
    second = await run_price_volume_scan(
        state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=_bars_fetch({"AAPL": later})
    )
    assert {e.kind for e in second.events} == {
        EventKind.PRICE_MOVE,
        EventKind.VOLUME_SPIKE,
    }
    assert second.emitted == 2


async def test_repeating_a_scan_emits_nothing_new(state):
    """Re-running the same scan must not re-publish the same detections."""
    fetch = _bars_fetch({"AAPL": _shock_frame()})
    await run_price_volume_scan(state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=fetch)

    later = _shock_frame()
    later.index = pd.bdate_range(end="2026-08-31", periods=40)
    fetch_later = _bars_fetch({"AAPL": later})
    first = await run_price_volume_scan(
        state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=fetch_later
    )
    second = await run_price_volume_scan(
        state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=fetch_later
    )
    assert first.emitted == 2
    assert second.emitted == 0
    assert second.detected == 0  # the cursor stops it before dedup even applies


async def test_provider_failure_leaves_the_cursor_untouched(state):
    """Advancing past a window that was never fetched would lose its events."""
    summary = await run_price_volume_scan(
        state,
        watchlist=AAPL_ONLY,
        observed_at=NOW,
        fetch=_bars_fetch(errors={"AAPL": "price download failed"}),
    )
    assert summary.errors == {"AAPL": "price download failed"}
    assert summary.symbols_checked == 0
    assert await state.get_cursor("price_move", "AAPL") is None


async def test_events_are_ordered_by_severity(state):
    """A future router will rank before acting; hand it an ordered list."""
    mild = _shock_frame(final_return=-0.05, final_volume=3_200_000)
    for symbol, frame in (("AAPL", _shock_frame()), ("NVDA", mild)):
        frame.index = pd.bdate_range(end="2026-08-28", periods=40)
    watchlist = Watchlist(items=(WatchItem(symbol="AAPL"), WatchItem(symbol="NVDA")))
    seed = _bars_fetch({"AAPL": _shock_frame(), "NVDA": mild})
    await run_price_volume_scan(state, watchlist=watchlist, observed_at=NOW, fetch=seed)

    frames = {}
    for symbol, base in (("AAPL", _shock_frame()), ("NVDA", mild)):
        moved = base.copy()
        moved.index = pd.bdate_range(end="2026-08-31", periods=40)
        frames[symbol] = moved
    summary = await run_price_volume_scan(
        state, watchlist=watchlist, observed_at=NOW, fetch=_bars_fetch(frames)
    )
    severities = [e.severity for e in summary.events]
    assert severities == sorted(severities, reverse=True)


async def test_empty_watchlist_is_reported_not_silently_completed(state):
    summary = await run_price_volume_scan(
        state, watchlist=Watchlist(), observed_at=NOW, fetch=_bars_fetch()
    )
    assert summary.status == "empty_watchlist"


async def test_a_symbol_opts_out_of_a_detector(state):
    """SPY files nothing and reports no earnings; only price/volume apply."""
    watchlist = Watchlist(
        items=(WatchItem(symbol="SPY", detectors=(EventKind.PRICE_MOVE,)),)
    )
    summary = await run_price_volume_scan(
        state,
        watchlist=watchlist,
        observed_at=NOW,
        fetch=_bars_fetch({"SPY": _shock_frame()}),
    )
    assert summary.cold_starts == 1  # price_move only, not volume_spike
    assert await state.get_cursor("volume_spike", "SPY") is None


# --- earnings ---------------------------------------------------------------


async def test_earnings_scan_detects_a_new_report(state):
    scheduled = (EarningsRow("2026-06-30", 1.40, None, None),)
    reported = (EarningsRow("2026-06-30", 1.40, 1.71, 20.4),)

    await run_earnings_scan(
        state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=lambda s: (scheduled, None)
    )
    summary = await run_earnings_scan(
        state, watchlist=AAPL_ONLY, observed_at=NOW, fetch=lambda s: (reported, None)
    )
    assert summary.emitted == 1
    assert summary.events[0].data["eps_actual"] == 1.71


async def test_earnings_provider_error_is_reported_and_not_cursored(state):
    summary = await run_earnings_scan(
        state,
        watchlist=AAPL_ONLY,
        observed_at=NOW,
        fetch=lambda s: ((), "earnings lookup failed"),
    )
    assert summary.errors == {"AAPL": "earnings lookup failed"}
    assert await state.get_cursor("earnings_release", "AAPL") is None


# --- filings ----------------------------------------------------------------


def _filing(accession: str) -> Filing:
    return Filing(
        accession_number=accession,
        form="8-K",
        filing_date=date(2026, 8, 29),
        report_date=None,
        acceptance_datetime=None,
        primary_document="doc.htm",
        items=("2.02",),
        url="https://www.sec.gov/Archives/edgar/data/320193/x/doc.htm",
    )


async def test_filings_scan_detects_a_new_accession(state):
    pinned = Watchlist(items=(WatchItem(symbol="AAPL", cik="0000320193"),))

    await run_filings_scan(
        state,
        watchlist=pinned,
        observed_at=NOW,
        fetch=lambda cik, **kw: ((_filing("a"),), None),
        resolve_cik=lambda item: item.cik,
    )
    summary = await run_filings_scan(
        state,
        watchlist=pinned,
        observed_at=NOW,
        fetch=lambda cik, **kw: ((_filing("b"), _filing("a")), None),
        resolve_cik=lambda item: item.cik,
    )
    assert summary.emitted == 1
    assert summary.events[0].data["accession_number"] == "b"


async def test_filings_scan_reports_an_unresolvable_cik(state):
    summary = await run_filings_scan(
        state,
        watchlist=AAPL_ONLY,
        observed_at=NOW,
        fetch=lambda cik, **kw: ((), None),
        resolve_cik=lambda item: None,
    )
    assert "no CIK" in summary.errors["AAPL"]
    assert summary.symbols_checked == 0
