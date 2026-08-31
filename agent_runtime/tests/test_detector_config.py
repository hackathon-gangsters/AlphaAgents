"""Tests for watchlist parsing and threshold configuration."""

from __future__ import annotations

from agent_runtime.detector.config import (
    Thresholds,
    load_thresholds,
    load_watchlist,
    watched_filing_forms,
)
from agent_runtime.detector.models import EventKind

WATCHLIST = """
defaults:
  detectors: [price_move, volume_spike]
symbols:
  - symbol: aapl
    cik: "320193"
  - symbol: SPY
    detectors: [price_move]
  - NVDA
"""


def _write(tmp_path, body: str, name: str = "watchlist.yaml"):
    path = tmp_path / name
    path.write_text(body)
    return path


def test_watchlist_normalizes_symbols_and_pads_cik(tmp_path):
    watchlist = load_watchlist(_write(tmp_path, WATCHLIST))
    assert [item.symbol for item in watchlist.items] == ["AAPL", "SPY", "NVDA"]
    assert watchlist.items[0].cik == "0000320193"  # EDGAR wants 10 digits


def test_a_bare_string_entry_is_accepted(tmp_path):
    watchlist = load_watchlist(_write(tmp_path, WATCHLIST))
    assert watchlist.items[2].symbol == "NVDA"
    assert watchlist.items[2].detectors is None  # inherits the file's defaults


def test_per_symbol_detectors_override_the_defaults(tmp_path):
    watchlist = load_watchlist(_write(tmp_path, WATCHLIST))
    assert [i.symbol for i in watchlist.for_kind(EventKind.PRICE_MOVE)] == [
        "AAPL",
        "SPY",
        "NVDA",
    ]
    assert [i.symbol for i in watchlist.for_kind(EventKind.VOLUME_SPIKE)] == [
        "AAPL",
        "NVDA",
    ]
    # The file's defaults exclude filings, so nothing opts in.
    assert watchlist.for_kind(EventKind.FILING_PUBLISHED) == ()


def test_json_watchlists_are_supported(tmp_path):
    body = '{"symbols": [{"symbol": "AAPL"}], "defaults": {"detectors": ["price_move"]}}'
    watchlist = load_watchlist(_write(tmp_path, body, "watchlist.json"))
    assert [i.symbol for i in watchlist.for_kind(EventKind.PRICE_MOVE)] == ["AAPL"]


def test_a_missing_watchlist_watches_nothing_instead_of_raising(tmp_path):
    """A bad path should stop the detector finding anything, not break the API."""
    assert load_watchlist(tmp_path / "absent.yaml").items == ()


def test_a_malformed_watchlist_watches_nothing_instead_of_raising(tmp_path):
    assert load_watchlist(_write(tmp_path, "not: [a, valid, watchlist")).items == ()


def test_an_entry_without_a_symbol_is_skipped(tmp_path):
    watchlist = load_watchlist(_write(tmp_path, "symbols:\n  - cik: '123'\n  - symbol: AAPL\n"))
    assert [item.symbol for item in watchlist.items] == ["AAPL"]


def test_the_shipped_watchlist_parses():
    """The file the compose stack mounts must actually load."""
    watchlist = load_watchlist("config/watchlist.yaml")
    assert [item.symbol for item in watchlist.items]
    # Every symbol watched for filings needs a CIK route; the shipped file pins them.
    assert all(item.cik for item in watchlist.for_kind(EventKind.FILING_PUBLISHED))
    # An ETF files nothing and reports no earnings.
    assert "SPY" not in {i.symbol for i in watchlist.for_kind(EventKind.EARNINGS_RELEASE)}


def test_thresholds_fall_back_to_defaults_on_a_bad_value(monkeypatch):
    monkeypatch.setenv("DETECTOR_PRICE_SIGMA", "not-a-number")
    assert load_thresholds().price_sigma == Thresholds().price_sigma


def test_thresholds_read_the_environment(monkeypatch):
    monkeypatch.setenv("DETECTOR_PRICE_SIGMA", "2.5")
    monkeypatch.setenv("DETECTOR_VOLUME_FLOOR", "250000")
    thresholds = load_thresholds()
    assert thresholds.price_sigma == 2.5
    assert thresholds.volume_floor == 250_000


def test_watched_forms_are_upper_cased_and_split(monkeypatch):
    monkeypatch.setenv("DETECTOR_FILING_FORMS", "8-k, 10-q ,")
    assert watched_filing_forms() == frozenset({"8-K", "10-Q"})
