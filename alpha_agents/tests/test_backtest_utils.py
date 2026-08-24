"""Unit tests for backtest utility functions — no real data needed."""

import datetime

import pandas as pd
import pytest

from alpha_agents.backtest.models import (
    FillTiming,
    OpenPosition,
    PositionSizing,
    Side,
    TimeSeriesPoint,
    Trade,
)
from alpha_agents.backtest.utils import (
    PriceLookup,
    allocate,
    build_price_lookup,
    compute_drawdown,
    compute_metrics,
    fill_price,
    get_price,
    mark_to_market,
    parse_date,
)


def _sample_bars() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "AAPL",
                "date": "2020-01-02",
                "open": 74.0,
                "high": 75.0,
                "low": 73.0,
                "close": 74.5,
                "adj_close": 74.5,
                "volume": 1000,
            },
            {
                "symbol": "AAPL",
                "date": "2020-01-03",
                "open": 74.5,
                "high": 76.0,
                "low": 74.0,
                "close": 75.5,
                "adj_close": 75.5,
                "volume": 1100,
            },
            {
                "symbol": "MSFT",
                "date": "2020-01-02",
                "open": 157.0,
                "high": 158.0,
                "low": 156.0,
                "close": 157.5,
                "adj_close": 157.5,
                "volume": 2000,
            },
        ]
    )


def _sample_lookup() -> PriceLookup:
    return build_price_lookup(_sample_bars())


# ----------------------------------------------------------------------
# Price helpers
# ----------------------------------------------------------------------


class TestBuildPriceLookup:
    def test_structure(self):
        lookup = _sample_lookup()
        assert "AAPL" in lookup
        assert "MSFT" in lookup
        assert "2020-01-02" in lookup["AAPL"]
        assert "2020-01-03" in lookup["AAPL"]
        assert lookup["AAPL"]["2020-01-02"]["adj_close"] == 74.5

    def test_all_columns_present(self):
        lookup = _sample_lookup()
        row = lookup["MSFT"]["2020-01-02"]
        assert set(row.keys()) == {"open", "high", "low", "close", "adj_close"}


class TestGetPrice:
    def test_hit(self):
        lookup = _sample_lookup()
        assert get_price(lookup, "AAPL", "2020-01-02", "adj_close") == 74.5

    def test_miss_symbol(self):
        lookup = _sample_lookup()
        assert get_price(lookup, "GOOG", "2020-01-02", "adj_close") is None

    def test_miss_date(self):
        lookup = _sample_lookup()
        assert get_price(lookup, "AAPL", "2099-01-01", "adj_close") is None


class TestFillPrice:
    def test_same_day_close(self):
        lookup = _sample_lookup()
        result = fill_price(
            lookup, "AAPL", FillTiming.SAME_DAY_CLOSE, "2020-01-02", "2020-01-03"
        )
        assert result == 74.5

    def test_next_day_open(self):
        lookup = _sample_lookup()
        result = fill_price(
            lookup, "AAPL", FillTiming.NEXT_DAY_OPEN, "2020-01-02", "2020-01-03"
        )
        assert result == 74.5  # AAPL open on 2020-01-03

    def test_next_day_open_last_day_fallback(self):
        lookup = _sample_lookup()
        result = fill_price(
            lookup, "AAPL", FillTiming.NEXT_DAY_OPEN, "2020-01-03", None
        )
        assert result == 75.5  # falls back to adj_close


class TestMarkToMarket:
    def test_long_position(self):
        lookup = _sample_lookup()
        positions = {
            "AAPL": OpenPosition(
                symbol="AAPL",
                side=Side.LONG,
                entry_date=datetime.date(2020, 1, 2),
                entry_price=74.0,
                shares=10.0,
                cost_basis=740.0,
            ),
        }
        mtm = mark_to_market(positions, lookup, "2020-01-03")
        assert mtm == 10.0 * 75.5

    def test_short_position(self):
        lookup = _sample_lookup()
        positions = {
            "AAPL": OpenPosition(
                symbol="AAPL",
                side=Side.SHORT,
                entry_date=datetime.date(2020, 1, 2),
                entry_price=74.0,
                shares=10.0,
                cost_basis=740.0,
            ),
        }
        mtm = mark_to_market(positions, lookup, "2020-01-03")
        assert mtm == -(10.0 * 75.5)

    def test_missing_price_uses_entry(self):
        lookup = _sample_lookup()
        positions = {
            "GOOG": OpenPosition(
                symbol="GOOG",
                side=Side.LONG,
                entry_date=datetime.date(2020, 1, 2),
                entry_price=100.0,
                shares=5.0,
                cost_basis=500.0,
            ),
        }
        mtm = mark_to_market(positions, lookup, "2020-01-02")
        assert mtm == 5.0 * 100.0

    def test_empty_positions(self):
        lookup = _sample_lookup()
        assert mark_to_market({}, lookup, "2020-01-02") == 0.0


# ----------------------------------------------------------------------
# Position sizing
# ----------------------------------------------------------------------


class TestAllocate:
    def test_equal_weight(self):
        lookup = _sample_lookup()
        positions: dict[str, OpenPosition] = {}
        result = allocate(
            PositionSizing.EQUAL_WEIGHT, 100_000.0, positions, lookup, "2020-01-02", 10
        )
        assert result == 10_000.0

    def test_equal_weight_limited_by_cash(self):
        lookup = _sample_lookup()
        positions = {
            "AAPL": OpenPosition(
                symbol="AAPL",
                side=Side.LONG,
                entry_date=datetime.date(2020, 1, 2),
                entry_price=74.5,
                shares=100.0,
                cost_basis=7450.0,
            ),
        }
        cash = 100.0
        result = allocate(
            PositionSizing.EQUAL_WEIGHT, cash, positions, lookup, "2020-01-02", 2
        )
        assert result == cash  # cash < target, so cash is the limit

    def test_inverse_volatility_not_implemented(self):
        lookup = _sample_lookup()
        with pytest.raises(NotImplementedError):
            allocate(
                PositionSizing.INVERSE_VOLATILITY,
                100_000.0,
                {},
                lookup,
                "2020-01-02",
                10,
            )


# ----------------------------------------------------------------------
# Drawdown
# ----------------------------------------------------------------------


class TestComputeDrawdown:
    def test_flat_curve(self):
        curve = [
            TimeSeriesPoint(date=datetime.date(2020, 1, i), value=100.0)
            for i in range(1, 6)
        ]
        dd = compute_drawdown(curve)
        assert all(p.value == 0.0 for p in dd)

    def test_peak_and_trough(self):
        curve = [
            TimeSeriesPoint(date=datetime.date(2020, 1, 1), value=100.0),
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=120.0),
            TimeSeriesPoint(date=datetime.date(2020, 1, 3), value=90.0),
            TimeSeriesPoint(date=datetime.date(2020, 1, 4), value=110.0),
        ]
        dd = compute_drawdown(curve)
        assert dd[0].value == 0.0
        assert dd[1].value == 0.0
        assert dd[2].value == pytest.approx((90 - 120) / 120, abs=1e-4)
        assert dd[3].value == pytest.approx((110 - 120) / 120, abs=1e-4)

    def test_empty(self):
        assert compute_drawdown([]) == []


# ----------------------------------------------------------------------
# Metrics
# ----------------------------------------------------------------------


class TestComputeMetrics:
    def test_known_values(self):
        curve = [
            TimeSeriesPoint(date=datetime.date(2020, 1, 1), value=100.0),
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=105.0),
            TimeSeriesPoint(date=datetime.date(2020, 1, 3), value=110.0),
        ]
        trades = [
            Trade(
                symbol="AAPL",
                side=Side.LONG,
                entry_date=datetime.date(2020, 1, 1),
                exit_date=datetime.date(2020, 1, 2),
                entry_price=100.0,
                exit_price=105.0,
                pnl_pct=5.0,
                holding_days=1,
            ),
            Trade(
                symbol="MSFT",
                side=Side.SHORT,
                entry_date=datetime.date(2020, 1, 1),
                exit_date=datetime.date(2020, 1, 3),
                entry_price=50.0,
                exit_price=45.0,
                pnl_pct=-10.0,
                holding_days=2,
            ),
        ]
        metrics = compute_metrics(curve, trades)

        assert metrics.total_return_pct == pytest.approx(10.0, abs=0.1)
        assert metrics.num_trades == 2
        assert metrics.win_rate_pct == pytest.approx(50.0, abs=0.1)
        assert metrics.avg_holding_days == pytest.approx(1.5, abs=0.1)
        assert metrics.max_drawdown_pct <= 0.0

    def test_no_trades(self):
        curve = [
            TimeSeriesPoint(date=datetime.date(2020, 1, 1), value=100.0),
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=100.0),
        ]
        metrics = compute_metrics(curve, [])
        assert metrics.num_trades == 0
        assert metrics.win_rate_pct == 0.0
        assert metrics.profit_factor == 0.0


# ----------------------------------------------------------------------
# Utilities
# ----------------------------------------------------------------------


class TestParseDate:
    def test_standard(self):
        assert parse_date("2020-01-15") == datetime.date(2020, 1, 15)

    def test_with_trailing_chars(self):
        assert parse_date("2020-01-15T00:00:00") == datetime.date(2020, 1, 15)
