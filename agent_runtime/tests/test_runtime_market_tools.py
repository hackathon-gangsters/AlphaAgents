"""Tests for deterministic, mocked Yahoo Finance Market Analyst tools."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from agent_runtime.workflow.analyst.utils import market_tools


def _history(rows: int = 250, include_volume: bool = True) -> pd.DataFrame:
    index = pd.bdate_range("2025-01-02", periods=rows)
    # An uptrend followed by a decline gives non-zero return and drawdown data.
    if rows <= 20:
        close = [100 + i for i in range(rows)]
    else:
        close = [100 + i for i in range(rows - 20)] + [rows + 79 - i for i in range(20)]
    data: dict[str, list[int]] = {"Close": close}
    if include_volume:
        data["Volume"] = [1_000_000 + i * 1_000 for i in range(rows)]
    return pd.DataFrame(data, index=index)


@pytest.fixture(autouse=True)
def clear_history_cache():
    market_tools._load_history.cache_clear()
    yield
    market_tools._load_history.cache_clear()


def _patch_ticker(monkeypatch, history: pd.DataFrame, calls: list[tuple] | None = None):
    class FakeTicker:
        def __init__(self, symbol: str):
            self.symbol = symbol

        def history(self, **kwargs):
            if calls is not None:
                calls.append((self.symbol, kwargs))
            return history.copy()

    monkeypatch.setattr(market_tools.yf, "Ticker", FakeTicker)


def test_snapshot_returns_current_and_52_week_context(monkeypatch):
    frame = _history()
    _patch_ticker(monkeypatch, frame)

    result = market_tools.get_market_snapshot(" msft ")

    assert result["status"] == "ok"
    assert result["symbol"] == "MSFT"
    assert result["source"] == market_tools.SOURCE
    assert result["as_of"] == frame.index[-1].date().isoformat()
    assert result["snapshot"]["close"] == float(frame["Close"].iloc[-1])
    assert result["snapshot"]["high_52w"] == float(frame["Close"].max())
    assert result["snapshot"]["low_52w"] == float(frame["Close"].min())
    assert result["snapshot"]["average_volume_20d"] is not None


def test_calculate_all_core_metrics(monkeypatch):
    frame = _history()
    _patch_ticker(monkeypatch, frame)

    result = market_tools.calculate_market_metrics(
        "MSFT",
        [
            "total_return",
            "realized_volatility",
            "max_drawdown",
            "moving_averages",
            "volume_trend",
        ],
        "2025-01-01",
        "2026-01-01",
    )

    assert result["status"] == "ok"
    assert set(result["metrics"]) == set(market_tools.SUPPORTED_METRICS)
    assert result["metrics"]["total_return"]["pct"] > 0
    assert result["metrics"]["realized_volatility"]["annualized_pct"] > 0
    assert result["metrics"]["max_drawdown"]["pct"] < 0
    assert result["metrics"]["moving_averages"]["ma_200"] is not None
    assert result["metrics"]["volume_trend"]["average_volume_change_pct"] is not None
    assert result["unavailable_metrics"] == {}


def test_default_period_and_matching_calls_reuse_cached_history(monkeypatch):
    calls: list[tuple] = []
    _patch_ticker(monkeypatch, _history(), calls)

    market_tools.get_market_snapshot("MSFT")
    result = market_tools.calculate_market_metrics("MSFT", ["total_return"])

    assert len(calls) == 1
    requested = result["requested_period"]
    assert date.fromisoformat(requested["end_date"]) - date.fromisoformat(
        requested["start_date"]
    ) == pd.Timedelta(days=365)


@pytest.mark.parametrize(
    ("call", "code"),
    [
        (lambda: market_tools.get_market_snapshot(" "), "symbol_required"),
        (
            lambda: market_tools.calculate_market_metrics(
                "MSFT", ["unknown_metric"]
            ),
            "unsupported_metric",
        ),
        (
            lambda: market_tools.calculate_market_metrics(
                "MSFT", ["total_return"], "2025-02-01", "2025-01-01"
            ),
            "invalid_date_range",
        ),
        (
            lambda: market_tools.calculate_market_metrics(
                "MSFT", ["total_return"], "not-a-date", "2025-01-01"
            ),
            "invalid_date",
        ),
    ],
)
def test_invalid_inputs_return_actionable_errors(call, code):
    result = call()
    assert result["status"] == "error"
    assert result["error"]["code"] == code


def test_empty_history_returns_tool_error(monkeypatch):
    _patch_ticker(monkeypatch, pd.DataFrame())

    result = market_tools.get_market_snapshot("MSFT")

    assert result["status"] == "error"
    assert result["error"]["code"] == "market_data_unavailable"


def test_missing_volume_and_short_history_are_reported(monkeypatch):
    _patch_ticker(monkeypatch, _history(rows=2, include_volume=False))

    result = market_tools.calculate_market_metrics(
        "MSFT",
        ["realized_volatility", "moving_averages", "volume_trend"],
        "2025-01-01",
        "2025-01-10",
    )

    assert result["status"] == "partial"
    assert result["metrics"]["moving_averages"]["ma_20"] is None
    assert "realized_volatility" in result["unavailable_metrics"]
    assert "volume_trend" in result["unavailable_metrics"]
