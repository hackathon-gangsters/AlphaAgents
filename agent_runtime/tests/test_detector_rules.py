"""Tests for the detection rules.

The rules are pure functions over already-fetched data plus a cursor, so every
threshold and cold-start boundary is exercised here with fixtures and no
mocking, no network, and no Redis.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest

from agent_runtime.detector.config import Thresholds
from agent_runtime.detector.detectors import (
    detect_earnings_release,
    detect_filing_published,
    detect_price_move,
    detect_volume_spike,
)
from agent_runtime.detector.models import EventKind
from agent_runtime.detector.providers.earnings import EarningsRow
from agent_runtime.detector.providers.edgar import Filing

NOW = datetime(2026, 8, 28, 21, 30, tzinfo=UTC)
THRESHOLDS = Thresholds()
SEEDED = {"last_session": "2026-08-27"}  # a cursor from a previous session


def _bars(
    *,
    sessions: int = 40,
    daily_return: float = 0.001,
    final_return: float | None = None,
    volume: float = 1_000_000,
    final_volume: float | None = None,
) -> pd.DataFrame:
    """A flat-ish price/volume series with an optional shock on the last bar."""
    index = pd.bdate_range(end="2026-08-28", periods=sessions)
    # Alternate the sign so the trailing window has a small non-zero sigma.
    steps = np.array([daily_return * (1 if i % 2 else -1) for i in range(sessions)])
    if final_return is not None:
        steps[-1] = final_return
    closes = 100.0 * np.cumprod(1 + steps)
    volumes = np.full(sessions, float(volume))
    if final_volume is not None:
        volumes[-1] = float(final_volume)
    return pd.DataFrame({"Close": closes, "Volume": volumes}, index=index)


# --- price move -------------------------------------------------------------


def test_price_move_cold_start_seeds_cursor_and_fires_nothing():
    """The first scan of a symbol must not replay history as live events."""
    outcome = detect_price_move("AAPL", _bars(final_return=-0.20), None, THRESHOLDS, NOW)
    assert outcome.events == ()
    assert outcome.cold_start is True
    assert outcome.cursor == {"last_session": "2026-08-28"}


def test_price_move_fires_on_a_large_move():
    outcome = detect_price_move(
        "AAPL", _bars(final_return=-0.10), SEEDED, THRESHOLDS, NOW
    )
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.kind is EventKind.PRICE_MOVE
    assert event.event_id == "price_move:AAPL:2026-08-28"
    assert event.event_date == date(2026, 8, 28)
    assert event.data["return_pct"] == pytest.approx(-10.0, abs=0.01)
    assert event.data["z_score"] < 0
    assert 0.0 < event.severity <= 1.0
    assert outcome.cursor == {"last_session": "2026-08-28"}


def test_price_move_ignores_an_ordinary_session_but_still_advances():
    """Nothing found is not the same as nothing examined: the cursor must move."""
    outcome = detect_price_move("AAPL", _bars(), SEEDED, THRESHOLDS, NOW)
    assert outcome.events == ()
    assert outcome.cursor == {"last_session": "2026-08-28"}


def test_price_move_absolute_floor_suppresses_a_high_sigma_tiny_move():
    """A quiet name can be many sigma on a move too small to be worth a look."""
    quiet = _bars(daily_return=0.00005, final_return=0.005)  # 0.5%, huge z
    outcome = detect_price_move("KO", quiet, SEEDED, THRESHOLDS, NOW)
    assert outcome.events == ()


def test_price_move_skips_an_already_processed_session():
    """A weekend or a re-run must not re-evaluate the same bar."""
    outcome = detect_price_move(
        "AAPL",
        _bars(final_return=-0.10),
        {"last_session": "2026-08-28"},
        THRESHOLDS,
        NOW,
    )
    assert outcome.events == ()
    assert outcome.cursor is None  # leave the stored watermark untouched


def test_price_move_threshold_boundary_is_respected():
    """Sanity-check that the sigma threshold, not luck, decides."""
    bars = _bars(final_return=-0.10)
    loose = detect_price_move("AAPL", bars, SEEDED, Thresholds(price_sigma=0.5), NOW)
    tight = detect_price_move("AAPL", bars, SEEDED, Thresholds(price_sigma=999.0), NOW)
    assert len(loose.events) == 1
    assert tight.events == ()


# --- volume spike -----------------------------------------------------------


def test_volume_spike_fires_above_the_ratio():
    outcome = detect_volume_spike(
        "AAPL", _bars(final_volume=5_000_000), SEEDED, THRESHOLDS, NOW
    )
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.kind is EventKind.VOLUME_SPIKE
    assert event.data["ratio"] == pytest.approx(5.0)
    assert event.data["volume"] == 5_000_000


def test_volume_spike_ignores_a_ratio_below_the_threshold():
    outcome = detect_volume_spike(
        "AAPL", _bars(final_volume=2_900_000), SEEDED, THRESHOLDS, NOW
    )
    assert outcome.events == ()
    assert outcome.cursor == {"last_session": "2026-08-28"}


def test_volume_spike_illiquid_floor_suppresses_a_meaningless_ratio():
    thin = _bars(volume=1_000, final_volume=50_000)  # 50x, but only 50k shares
    outcome = detect_volume_spike("THIN", thin, SEEDED, THRESHOLDS, NOW)
    assert outcome.events == ()


def test_volume_spike_uses_the_median_so_a_prior_spike_does_not_mask_one():
    """A mean would be dragged up by last week's spike; a median is not."""
    bars = _bars(final_volume=4_000_000)
    bars.iloc[-10, bars.columns.get_loc("Volume")] = 60_000_000  # an old spike
    outcome = detect_volume_spike("AAPL", bars, SEEDED, THRESHOLDS, NOW)
    assert len(outcome.events) == 1


# --- earnings ---------------------------------------------------------------


def _earnings_row(period: str, actual: float | None, surprise: float | None = None):
    return EarningsRow(
        period_key=period, eps_estimate=1.40, eps_actual=actual, surprise_pct=surprise
    )


def test_earnings_cold_start_records_reported_quarters_silently():
    rows = [_earnings_row("2026-06-30", 1.71, 20.4), _earnings_row("2026-09-30", None)]
    outcome = detect_earnings_release("AAPL", rows, None, NOW)
    assert outcome.events == ()
    assert outcome.cold_start is True
    assert outcome.cursor == {"reported": ["2026-06-30"]}


def test_earnings_fires_when_reported_eps_first_appears():
    """The edge trigger is the data appearing, not the calendar date passing."""
    cursor = {"reported": ["2026-03-31"]}
    rows = [_earnings_row("2026-06-30", 1.71, 20.4), _earnings_row("2026-03-31", 1.20)]
    outcome = detect_earnings_release("AAPL", rows, cursor, NOW)
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.event_id == "earnings_release:AAPL:2026-06-30"
    assert event.data["eps_actual"] == 1.71
    assert event.data["surprise_pct"] == 20.4
    assert "2026-06-30" in outcome.cursor["reported"]


def test_earnings_does_not_fire_on_a_merely_scheduled_quarter():
    cursor = {"reported": ["2026-06-30"]}
    rows = [_earnings_row("2026-09-30", None), _earnings_row("2026-06-30", 1.71)]
    outcome = detect_earnings_release("AAPL", rows, cursor, NOW)
    assert outcome.events == ()


def test_earnings_does_not_re_fire_a_known_quarter():
    cursor = {"reported": ["2026-06-30"]}
    rows = [_earnings_row("2026-06-30", 1.71)]
    outcome = detect_earnings_release("AAPL", rows, cursor, NOW)
    assert outcome.events == ()


# --- filings ----------------------------------------------------------------


def _filing(accession: str, form: str = "8-K", items: tuple[str, ...] = ()) -> Filing:
    return Filing(
        accession_number=accession,
        form=form,
        filing_date=date(2026, 8, 29),
        report_date=date(2026, 8, 28),
        acceptance_datetime="2026-08-29T16:31:04-04:00",
        primary_document="doc.htm",
        items=items,
        url="https://www.sec.gov/Archives/edgar/data/320193/x/doc.htm",
    )


def test_filings_cold_start_records_the_page_silently():
    outcome = detect_filing_published("AAPL", [_filing("0000-1"), _filing("0000-2")], None, NOW)
    assert outcome.events == ()
    assert outcome.cold_start is True
    assert outcome.cursor == {"seen": ["0000-1", "0000-2"]}


def test_filings_fire_only_for_unseen_accession_numbers():
    cursor = {"seen": ["0000-2"]}
    filings = [_filing("0000-1", items=("2.02", "9.01")), _filing("0000-2")]
    outcome = detect_filing_published("AAPL", filings, cursor, NOW)
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.event_id == "filing_published:AAPL:0000-1"
    assert event.data["items"] == ["2.02", "9.01"]
    assert event.severity == 0.7  # an 8-K outranks a periodic report
    assert set(outcome.cursor["seen"]) == {"0000-1", "0000-2"}


def test_filings_rank_an_8k_above_a_10q():
    cursor = {"seen": []}
    outcome = detect_filing_published(
        "AAPL", [_filing("a", form="8-K"), _filing("b", form="10-Q")], cursor, NOW
    )
    severities = {e.data["form"]: e.severity for e in outcome.events}
    assert severities["8-K"] > severities["10-Q"]


def test_filings_cursor_retains_older_entries_after_a_new_page():
    cursor = {"seen": ["old-1", "old-2"]}
    outcome = detect_filing_published("AAPL", [_filing("new-1")], cursor, NOW)
    assert outcome.cursor["seen"] == ["new-1", "old-1", "old-2"]
