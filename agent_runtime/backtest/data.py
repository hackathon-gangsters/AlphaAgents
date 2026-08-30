"""Historical-data contracts and a one-request Yahoo Finance adapter."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
from collections.abc import Sequence
from datetime import date, datetime, timezone
from typing import Protocol

import pandas as pd
import yfinance as yf
from pydantic import Field, field_validator, model_validator

from agent_runtime.backtest.contracts import MarketDataRequest
from agent_runtime.backtest.models import FrozenBacktestModel
from agent_runtime.backtest.symbols import (
    YahooSymbolError,
    resolve_yahoo_symbol,
    resolve_yahoo_symbols,
)
from agent_runtime.config import YFINANCE_TIMEOUT_SECONDS

_PRICE_FIELDS = {"Open", "High", "Low", "Close", "Adj Close", "Volume"}


class MarketDataAcquisitionError(RuntimeError):
    """A structured boundary exception for unavailable or malformed bars."""


class TransientMarketDataAcquisitionError(MarketDataAcquisitionError):
    """A provider-transport failure that the experiment runner may retry."""


class MarketBar(FrozenBacktestModel):
    """One normalized daily OHLCV bar using a timezone-free trading date."""

    symbol: str = Field(min_length=1)
    date: date
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    adj_close: float = Field(gt=0)
    volume: float = Field(ge=0)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        try:
            return resolve_yahoo_symbol(value)
        except YahooSymbolError as error:
            raise ValueError(str(error)) from error

    @model_validator(mode="after")
    def bar_is_ohlc_consistent(self) -> MarketBar:
        values = (
            self.open,
            self.high,
            self.low,
            self.close,
            self.adj_close,
            self.volume,
        )
        if not all(math.isfinite(value) for value in values):
            raise ValueError("market-bar values must be finite")
        if self.low > self.high:
            raise ValueError("market-bar low cannot exceed high")
        if not self.low <= self.open <= self.high:
            raise ValueError("market-bar open must fall within low/high")
        if not self.low <= self.close <= self.high:
            raise ValueError("market-bar close must fall within low/high")
        return self


class SymbolCoverage(FrozenBacktestModel):
    symbol: str = Field(min_length=1)
    requested_start_date: date
    requested_end_date: date
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    observation_count: int = Field(ge=0)
    has_test_window_data: bool


class MarketDataSnapshot(FrozenBacktestModel):
    """Frozen, normalized bars acquired once and reused by every engine run."""

    request: MarketDataRequest
    provider: str = "yfinance"
    provider_library_version: str
    fetched_at: datetime
    data_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    bars: tuple[MarketBar, ...]
    coverage: tuple[SymbolCoverage, ...]
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def snapshot_hash_and_order_are_canonical(self) -> MarketDataSnapshot:
        bars = tuple(sorted(self.bars, key=lambda item: (item.symbol, item.date)))
        if bars != self.bars:
            raise ValueError(
                "market-data snapshot bars must be sorted by symbol and date"
            )
        keys = [(bar.symbol, bar.date) for bar in self.bars]
        if len(keys) != len(set(keys)):
            raise ValueError(
                "market-data snapshot bars must not contain duplicate symbol/date rows"
            )
        expected_hash = market_data_hash(self.bars)
        if self.data_hash != expected_hash:
            raise ValueError("data_hash does not match canonical normalized bars")
        return self

    @classmethod
    def from_bars(
        cls,
        *,
        request: MarketDataRequest,
        bars: Sequence[MarketBar],
        provider: str = "in_memory",
        provider_library_version: str = "unknown",
        fetched_at: datetime | None = None,
        warnings: Sequence[str] = (),
    ) -> MarketDataSnapshot:
        normalized = tuple(sorted(bars, key=lambda item: (item.symbol, item.date)))
        _ensure_unique_bars(normalized)
        coverage = build_coverage(request, normalized, ())
        return cls(
            request=request,
            provider=provider,
            provider_library_version=provider_library_version,
            fetched_at=fetched_at or datetime.now(timezone.utc),
            data_hash=market_data_hash(normalized),
            bars=normalized,
            coverage=coverage,
            warnings=tuple(warnings),
        )


class HistoricalDataProvider(Protocol):
    """The engine's narrow data-acquisition boundary."""

    def fetch(
        self, request: MarketDataRequest, symbols: Sequence[str]
    ) -> MarketDataSnapshot:
        """Fetch one normalized snapshot for the requested symbols."""


class InMemoryHistoricalDataProvider:
    """Deterministic provider used by engine tests and local experiments."""

    def __init__(self, bars: Sequence[MarketBar]) -> None:
        self._bars = tuple(bars)
        self.fetch_count = 0

    def fetch(
        self, request: MarketDataRequest, symbols: Sequence[str]
    ) -> MarketDataSnapshot:
        self.fetch_count += 1
        requested_symbols = set(_normalize_symbols(symbols))
        selected = tuple(
            bar
            for bar in self._bars
            if bar.symbol in requested_symbols and bar.date <= request.test_end_date
        )
        if not selected:
            raise MarketDataAcquisitionError(
                "No bars available for the requested symbols."
            )
        return MarketDataSnapshot.from_bars(
            request=request,
            bars=selected,
            provider="in_memory",
            provider_library_version="test",
        )

    def fetch_snapshot(
        self, request: MarketDataRequest, symbols: Sequence[str]
    ) -> MarketDataSnapshot:
        """Alias kept for callers that name the returned object explicitly."""
        return self.fetch(request, symbols)


class YFinanceDataProvider:
    """Fetch daily Yahoo bars exactly once for a frozen request.

    ``yfinance`` treats its end value as exclusive.  The domain request uses
    inclusive dates, so this adapter adds one calendar day before calling it.
    ``threads`` and ``progress`` are adapter operations, not research knobs.
    """

    def __init__(self, *, timeout_seconds: float = YFINANCE_TIMEOUT_SECONDS) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        self._timeout_seconds = timeout_seconds

    def fetch(
        self, request: MarketDataRequest, symbols: Sequence[str]
    ) -> MarketDataSnapshot:
        normalized_symbols = _normalize_symbols(symbols)
        if not normalized_symbols:
            raise MarketDataAcquisitionError("At least one symbol is required.")

        start = _warmup_start(request)
        end_exclusive = pd.Timestamp(request.test_end_date) + pd.Timedelta(days=1)
        try:
            raw = yf.download(
                tickers=list(normalized_symbols),
                start=start.isoformat(),
                end=end_exclusive.date().isoformat(),
                interval=request.interval,
                auto_adjust=request.auto_adjust,
                actions=request.actions,
                repair=request.repair,
                prepost=request.prepost,
                threads=False,
                progress=False,
                group_by="column",
                timeout=self._timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - this is an external boundary.
            raise TransientMarketDataAcquisitionError(
                f"Yahoo Finance acquisition failed: {exc}"
            ) from exc

        bars, warnings = normalize_yfinance_response(
            raw,
            symbols=normalized_symbols,
            auto_adjust=request.auto_adjust,
        )
        if not bars:
            raise MarketDataAcquisitionError(
                "Yahoo Finance returned no usable daily bars."
            )
        coverage = build_coverage(request, bars, normalized_symbols)
        missing = [item.symbol for item in coverage if not item.has_test_window_data]
        if missing:
            warnings.append(
                "No in-window bars were returned for: " + ", ".join(missing)
            )
        return MarketDataSnapshot(
            request=request,
            provider="yfinance",
            provider_library_version=_yfinance_version(),
            fetched_at=datetime.now(timezone.utc),
            data_hash=market_data_hash(bars),
            bars=tuple(bars),
            coverage=coverage,
            warnings=tuple(warnings),
        )

    def fetch_snapshot(
        self, request: MarketDataRequest, symbols: Sequence[str]
    ) -> MarketDataSnapshot:
        return self.fetch(request, symbols)


def normalize_yfinance_response(
    response: pd.DataFrame,
    *,
    symbols: Sequence[str],
    auto_adjust: bool,
) -> tuple[tuple[MarketBar, ...], list[str]]:
    """Normalize either shape produced by ``yf.download`` into ``MarketBar``.

    Yahoo has emitted both ``(Price, Ticker)`` and ``(Ticker, Price)``
    MultiIndex columns across versions.  This parser accepts both, removes
    duplicate symbol/date rows, and never hashes provider-specific column order.
    """
    if not isinstance(response, pd.DataFrame) or response.empty:
        return (), ["Yahoo Finance returned an empty response."]

    normalized_symbols = _normalize_symbols(symbols)
    warnings: list[str] = []
    rows: list[dict[str, object]] = []
    frames = _symbol_frames(response, normalized_symbols)
    for symbol in normalized_symbols:
        frame = frames.get(symbol)
        if frame is None or frame.empty:
            warnings.append(f"No rows returned for {symbol}.")
            continue
        frame = frame.copy()
        frame.columns = [str(column) for column in frame.columns]
        required = {"Open", "High", "Low", "Close"}
        if not required.issubset(frame.columns):
            warnings.append(f"Rows for {symbol} omitted required OHLC columns.")
            continue
        if "Volume" not in frame.columns:
            frame["Volume"] = 0.0
            warnings.append(f"Rows for {symbol} omitted Volume; normalized as zero.")
        adj_close_is_synthesized = "Adj Close" not in frame.columns
        if "Adj Close" not in frame.columns:
            if auto_adjust:
                frame["Adj Close"] = frame["Close"]
            else:
                warnings.append(f"Rows for {symbol} omitted Adj Close.")
                continue
        for timestamp, row in frame.iterrows():
            values = {
                name: pd.to_numeric(row[name], errors="coerce")
                for name in ("Open", "High", "Low", "Close", "Adj Close", "Volume")
            }
            if any(pd.isna(value) for value in values.values()):
                warnings.append(f"Dropped incomplete {symbol} bar on {timestamp!s}.")
                continue
            low = float(values["Low"])
            high = float(values["High"])
            open_price = _clamp_near_boundary_price(
                float(values["Open"]), low=low, high=high
            )
            close = _clamp_near_boundary_price(
                float(values["Close"]), low=low, high=high
            )
            rows.append(
                {
                    "symbol": symbol,
                    "date": pd.Timestamp(timestamp).date(),
                    "open": open_price,
                    "high": high,
                    "low": low,
                    "close": close,
                    "adj_close": (
                        close if adj_close_is_synthesized else float(values["Adj Close"])
                    ),
                    "volume": float(values["Volume"]),
                }
            )

    if not rows:
        return (), warnings
    table = pd.DataFrame(rows).sort_values(["symbol", "date"], kind="stable")
    duplicate_count = int(table.duplicated(["symbol", "date"], keep="last").sum())
    if duplicate_count:
        warnings.append(f"Removed {duplicate_count} duplicate symbol/date bar(s).")
        table = table.drop_duplicates(["symbol", "date"], keep="last")
    bars = tuple(MarketBar.model_validate(row) for row in table.to_dict("records"))
    return bars, warnings


def _clamp_near_boundary_price(
    value: float,
    *,
    low: float,
    high: float,
) -> float:
    """Clamp insignificant Yahoo adjustment roundoff to an OHLC boundary."""
    if value < low and math.isclose(value, low, rel_tol=1e-12):
        return low
    if value > high and math.isclose(value, high, rel_tol=1e-12):
        return high
    return value


def market_data_hash(bars: Sequence[MarketBar]) -> str:
    """Hash only canonical normalized bars, not volatile retrieval provenance."""
    payload = [
        {
            "symbol": bar.symbol,
            "date": bar.date.isoformat(),
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "adj_close": bar.adj_close,
            "volume": bar.volume,
        }
        for bar in sorted(bars, key=lambda item: (item.symbol, item.date))
    ]
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_coverage(
    request: MarketDataRequest,
    bars: Sequence[MarketBar],
    symbols: Sequence[str],
) -> tuple[SymbolCoverage, ...]:
    """Summarize actual bars for every requested symbol in sorted order."""
    all_symbols = (
        _normalize_symbols(symbols)
        if symbols
        else tuple(sorted({bar.symbol for bar in bars}))
    )
    coverage: list[SymbolCoverage] = []
    for symbol in all_symbols:
        symbol_bars = [bar for bar in bars if bar.symbol == symbol]
        in_window = [
            bar
            for bar in symbol_bars
            if request.test_start_date <= bar.date <= request.test_end_date
        ]
        coverage.append(
            SymbolCoverage(
                symbol=symbol,
                requested_start_date=request.test_start_date,
                requested_end_date=request.test_end_date,
                actual_start_date=min((bar.date for bar in symbol_bars), default=None),
                actual_end_date=max((bar.date for bar in symbol_bars), default=None),
                observation_count=len(symbol_bars),
                has_test_window_data=bool(in_window),
            )
        )
    return tuple(coverage)


def _symbol_frames(
    response: pd.DataFrame, symbols: Sequence[str]
) -> dict[str, pd.DataFrame]:
    if not isinstance(response.columns, pd.MultiIndex):
        # yfinance uses simple columns only for a single ticker.
        return {symbols[0]: response} if len(symbols) == 1 else {}

    frames: dict[str, pd.DataFrame] = {}
    columns = response.columns
    for symbol in symbols:
        selected: dict[str, pd.Series] = {}
        for column in columns:
            labels = tuple(str(part) for part in column)
            if symbol not in labels:
                continue
            field = next((label for label in labels if label in _PRICE_FIELDS), None)
            if field is not None:
                selected[field] = response[column]
        if selected:
            frames[symbol] = pd.DataFrame(selected, index=response.index)
    return frames


def _warmup_start(request: MarketDataRequest) -> date:
    if request.warmup_trading_days == 0:
        return request.test_start_date
    return (
        pd.Timestamp(request.test_start_date)
        - pd.offsets.BDay(request.warmup_trading_days)
    ).date()


def _normalize_symbols(symbols: Sequence[str]) -> tuple[str, ...]:
    try:
        return resolve_yahoo_symbols(symbols)
    except YahooSymbolError as error:
        raise MarketDataAcquisitionError(str(error)) from error


def _ensure_unique_bars(bars: Sequence[MarketBar]) -> None:
    keys = [(bar.symbol, bar.date) for bar in bars]
    if len(keys) != len(set(keys)):
        raise ValueError(
            "MarketDataSnapshot.from_bars received duplicate symbol/date bars"
        )


def _yfinance_version() -> str:
    try:
        return importlib.metadata.version("yfinance")
    except importlib.metadata.PackageNotFoundError:
        return getattr(yf, "__version__", "unknown")
