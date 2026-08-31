"""Unit coverage for provider-safe Yahoo Finance symbol resolution."""

from __future__ import annotations

import pytest

from agent_runtime.backtest.symbols import (
    YahooSymbolError,
    resolve_yahoo_symbol,
    resolve_yahoo_symbols,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    (
        ("spx", "^GSPC"),
        ("SPX500", "^GSPC"),
        ("^gspc", "^GSPC"),
        ("aapl", "AAPL"),
        ("BRK-B", "BRK-B"),
        ("btcusd", "BTC-USD"),
        ("EURUSD", "EURUSD=X"),
        ("GC=F", "GC=F"),
    ),
)
def test_resolve_yahoo_symbol_canonicalizes_supported_forms(raw, expected):
    assert resolve_yahoo_symbol(raw) == expected


@pytest.mark.parametrize("raw", ("", " ", "AAPL/../", "AAPL;DROP", "AAPL=X=Y"))
def test_resolve_yahoo_symbol_rejects_unsafe_forms(raw):
    with pytest.raises(YahooSymbolError):
        resolve_yahoo_symbol(raw)


def test_resolve_yahoo_symbols_rejects_aliases_that_collapse_to_one_symbol():
    with pytest.raises(YahooSymbolError, match="unique after Yahoo Finance resolution"):
        resolve_yahoo_symbols(("SPX", "^GSPC"))
