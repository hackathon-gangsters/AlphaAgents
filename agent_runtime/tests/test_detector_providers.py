"""Tests for the detector's provider adapters.

Provider responses are stubbed rather than fetched, so these run offline.  They
cover the parsing and windowing decisions that are easy to get quietly wrong:
the shape ``yf.download`` returns, yfinance's renamed earnings columns, and the
EDGAR feed window.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from agent_runtime.detector.providers import bars as bars_provider
from agent_runtime.detector.providers import earnings as earnings_provider
from agent_runtime.detector.providers import edgar as edgar_provider

INDEX = pd.bdate_range(end="2026-08-28", periods=30)
FIELDS = ["Open", "High", "Low", "Close", "Volume"]


def _frame(columns) -> pd.DataFrame:
    return pd.DataFrame(
        np.ones((len(INDEX), len(columns))) * 1_000_000, index=INDEX, columns=columns
    )


# --- bars -------------------------------------------------------------------


@pytest.mark.parametrize(
    "columns",
    [
        pd.MultiIndex.from_product([["AAPL", "NVDA"], FIELDS]),  # group_by="ticker"
        pd.MultiIndex.from_product([FIELDS, ["AAPL", "NVDA"]]),  # group_by="column"
    ],
    ids=["ticker-grouped", "column-grouped"],
)
def test_batched_download_shapes_are_normalized(columns, monkeypatch):
    """yf.download's column layout varies by ticker count, group_by and version."""
    monkeypatch.setattr(bars_provider.yf, "download", lambda **kw: _frame(columns))
    frames, errors = bars_provider.fetch_daily_bars(["AAPL", "NVDA"], min_sessions=10)
    assert set(frames) == {"AAPL", "NVDA"}
    assert set(FIELDS) <= set(frames["AAPL"].columns)
    assert errors == {}


def test_a_single_ticker_flat_frame_is_normalized(monkeypatch):
    monkeypatch.setattr(bars_provider.yf, "download", lambda **kw: _frame(FIELDS))
    frames, _ = bars_provider.fetch_daily_bars(["AAPL"], min_sessions=10)
    assert "AAPL" in frames


def test_a_symbol_with_too_little_history_is_an_error_not_a_frame(monkeypatch):
    """Callers should never have to re-check length before running a rule."""
    monkeypatch.setattr(bars_provider.yf, "download", lambda **kw: _frame(FIELDS))
    frames, errors = bars_provider.fetch_daily_bars(["AAPL"], min_sessions=500)
    assert frames == {}
    assert "usable sessions" in errors["AAPL"]


def test_a_download_failure_is_reported_per_symbol(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(bars_provider.yf, "download", boom)
    frames, errors = bars_provider.fetch_daily_bars(["AAPL", "NVDA"])
    assert frames == {}
    assert set(errors) == {"AAPL", "NVDA"}


def test_no_symbols_makes_no_request(monkeypatch):
    def boom(**kwargs):  # pragma: no cover - must never be called
        raise AssertionError("should not fetch for an empty watchlist")

    monkeypatch.setattr(bars_provider.yf, "download", boom)
    assert bars_provider.fetch_daily_bars([]) == ({}, {})


# --- earnings ---------------------------------------------------------------


class _FakeTicker:
    def __init__(self, frame):
        self._frame = frame

    def get_earnings_dates(self, limit):
        return self._frame


@pytest.mark.parametrize(
    ("estimate_col", "actual_col", "surprise_col"),
    [
        ("EPS Estimate", "Reported EPS", "Surprise(%)"),
        ("epsEstimate", "epsActual", "surprisePercent"),
    ],
    ids=["display-names", "camel-case"],
)
def test_earnings_column_spellings_are_tolerated(
    estimate_col, actual_col, surprise_col, monkeypatch
):
    """yfinance has renamed these between releases; accept any known spelling."""
    frame = pd.DataFrame(
        {estimate_col: [1.40, 1.30], actual_col: [1.71, np.nan], surprise_col: [20.4, np.nan]},
        index=pd.to_datetime(["2026-06-30", "2026-09-30"]),
    )
    monkeypatch.setattr(earnings_provider.yf, "Ticker", lambda s: _FakeTicker(frame))

    rows, error = earnings_provider.fetch_earnings("AAPL")
    assert error is None
    assert [r.period_key for r in rows] == ["2026-09-30", "2026-06-30"]  # newest first
    reported = [r for r in rows if r.reported]
    assert len(reported) == 1
    assert reported[0].eps_actual == 1.71
    assert reported[0].surprise_pct == 20.4


def test_a_scheduled_quarter_reads_as_not_reported(monkeypatch):
    """NaN must become None, or every scheduled quarter looks like a release."""
    frame = pd.DataFrame(
        {"EPS Estimate": [1.30], "Reported EPS": [np.nan], "Surprise(%)": [np.nan]},
        index=pd.to_datetime(["2026-09-30"]),
    )
    monkeypatch.setattr(earnings_provider.yf, "Ticker", lambda s: _FakeTicker(frame))
    rows, _ = earnings_provider.fetch_earnings("AAPL")
    assert rows[0].reported is False
    assert rows[0].eps_actual is None


def test_an_earnings_failure_is_reported_not_raised(monkeypatch):
    def boom(symbol):
        raise RuntimeError("rate limited")

    monkeypatch.setattr(earnings_provider.yf, "Ticker", boom)
    rows, error = earnings_provider.fetch_earnings("AAPL")
    assert rows == ()
    assert "rate limited" in error


# --- EDGAR ------------------------------------------------------------------


def _submissions(entries: list[tuple[str, str, str]]) -> dict:
    """Build a column-oriented `filings.recent` from (form, date, accession)."""
    return {
        "filings": {
            "recent": {
                "form": [e[0] for e in entries],
                "filingDate": [e[1] for e in entries],
                "accessionNumber": [e[2] for e in entries],
                "reportDate": ["" for _ in entries],
                "acceptanceDateTime": ["" for _ in entries],
                "primaryDocument": ["doc.htm" for _ in entries],
                "items": ["" for _ in entries],
            }
        }
    }


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _stub_edgar(monkeypatch, entries):
    monkeypatch.setattr(edgar_provider, "SEC_USER_AGENT", "AlphaAgents/0.1 test@example.com")
    monkeypatch.setattr(
        edgar_provider.httpx, "get", lambda *a, **kw: _FakeResponse(_submissions(entries))
    )


def test_a_prolific_filer_does_not_bury_its_8k(monkeypatch):
    """The window bounds matching filings, not feed entries.

    JPM files thousands of structured-note prospectuses ahead of its most recent
    8-K; a window over raw entries would never reach one.
    """
    today = date.today().isoformat()
    entries = [("424B2", today, f"noise-{i}") for i in range(3000)]
    entries.append(("8-K", today, "the-8k"))
    _stub_edgar(monkeypatch, entries)

    filings, error = edgar_provider.fetch_filings("19617", forms=frozenset({"8-K"}))
    assert error is None
    assert [f.accession_number for f in filings] == ["the-8k"]


def test_filings_older_than_the_horizon_are_ignored(monkeypatch):
    recent = (date.today() - timedelta(days=5)).isoformat()
    ancient = (date.today() - timedelta(days=400)).isoformat()
    _stub_edgar(monkeypatch, [("8-K", recent, "new"), ("8-K", ancient, "old")])

    filings, _ = edgar_provider.fetch_filings("19617", forms=frozenset({"8-K"}))
    assert [f.accession_number for f in filings] == ["new"]


def test_the_match_limit_is_respected(monkeypatch):
    today = date.today().isoformat()
    _stub_edgar(monkeypatch, [("8-K", today, f"a-{i}") for i in range(10)])
    filings, _ = edgar_provider.fetch_filings("19617", forms=frozenset({"8-K"}), limit=3)
    assert len(filings) == 3


def test_the_document_url_is_built_from_the_accession(monkeypatch):
    today = date.today().isoformat()
    _stub_edgar(monkeypatch, [("8-K", today, "0000320193-26-000018")])
    filings, _ = edgar_provider.fetch_filings("0000320193", forms=frozenset({"8-K"}))
    assert filings[0].url == (
        "https://www.sec.gov/Archives/edgar/data/320193/"
        "000032019326000018/doc.htm"
    )


def test_a_missing_user_agent_fails_loudly(monkeypatch):
    """The SEC blocks anonymous requests; say so rather than retrying forever."""
    monkeypatch.setattr(edgar_provider, "SEC_USER_AGENT", "")
    filings, error = edgar_provider.fetch_filings("19617", forms=frozenset({"8-K"}))
    assert filings == ()
    assert "SEC_USER_AGENT" in error
