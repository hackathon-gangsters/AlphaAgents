"""Provider-safe Yahoo Finance symbol canonicalization.

This module is deliberately network-free.  It resolves familiar broker and
trader aliases into the exact symbols used by Yahoo Finance, while leaving
existence and historical coverage to the acquisition boundary.
"""

from __future__ import annotations

import re
from collections.abc import Sequence


class YahooSymbolError(ValueError):
    """A requested symbol cannot safely be sent to Yahoo Finance."""


# Known crypto base currencies (validated after stripping a quote suffix).
_CRYPTO_BASES = frozenset(
    {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "LTC", "BCH", "DOT", "AVAX", "LINK"}
)
_CRYPTO_QUOTES = ("USDT", "USDC", "USD")
_FOREX_CURRENCIES = frozenset(
    {
        "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD",
        "CNY", "CNH", "HKD", "SGD", "SEK", "NOK", "DKK", "PLN",
        "MXN", "ZAR", "TRY", "INR", "KRW", "BRL", "RUB", "THB",
    }
)

# Broker/trader spellings -> Yahoo Finance ticker.  Keep this mapping here so
# Research, Validation, and Yahoo-backed analyst tools share one vocabulary.
YAHOO_SYMBOL_ALIASES = {
    "XAUUSD": "GC=F", "XAU": "GC=F", "GOLD": "GC=F",
    "XAGUSD": "SI=F", "XAG": "SI=F", "SILVER": "SI=F",
    "XPTUSD": "PL=F", "XPDUSD": "PA=F",
    "WTICOUSD": "CL=F", "USOIL": "CL=F", "WTI": "CL=F",
    "BCOUSD": "BZ=F", "UKOIL": "BZ=F", "BRENT": "BZ=F",
    "NATGAS": "NG=F", "XNGUSD": "NG=F",
    "COPPER": "HG=F", "XCUUSD": "HG=F",
    "SPX500": "^GSPC", "US500": "^GSPC", "SPX": "^GSPC",
    "NAS100": "^NDX", "US100": "^NDX", "USTEC": "^NDX",
    "US30": "^DJI", "DJI30": "^DJI", "WS30": "^DJI",
    "GER40": "^GDAXI", "GER30": "^GDAXI", "DE40": "^GDAXI",
    "UK100": "^FTSE", "JP225": "^N225", "JPN225": "^N225",
    "FRA40": "^FCHI", "EU50": "^STOXX50E", "HK50": "^HSI",
}

_PLAIN_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,30}$")
_INDEX_SYMBOL = re.compile(r"^\^[A-Z0-9][A-Z0-9.\-]{0,30}$")
_SUFFIX_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,30}=[A-Z]$")


def crypto_base(raw: str) -> str | None:
    """Return the known crypto base in a USD/USDT/USDC representation."""
    if not isinstance(raw, str):
        return None
    compact = raw.strip().upper().rstrip("+").replace("-", "")
    for quote in _CRYPTO_QUOTES:
        if compact.endswith(quote):
            base = compact[: -len(quote)]
            return base if base in _CRYPTO_BASES else None
    return None


def resolve_yahoo_symbol(raw: str) -> str:
    """Return one canonical, syntactically safe Yahoo Finance symbol.

    The resolver performs no availability lookup.  A valid symbol may still
    have no price history for a requested window; acquisition owns that check.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise YahooSymbolError("symbol must be a non-empty Yahoo Finance symbol")

    symbol = raw.strip().upper().rstrip("+")
    base = crypto_base(symbol)
    if symbol in YAHOO_SYMBOL_ALIASES:
        canonical = YAHOO_SYMBOL_ALIASES[symbol]
    elif base is not None:
        canonical = f"{base}-USD"
    elif (
        len(symbol) == 6
        and symbol[:3] in _FOREX_CURRENCIES
        and symbol[3:] in _FOREX_CURRENCIES
    ):
        canonical = f"{symbol}=X"
    else:
        canonical = symbol

    if not (
        _PLAIN_SYMBOL.fullmatch(canonical)
        or _INDEX_SYMBOL.fullmatch(canonical)
        or _SUFFIX_SYMBOL.fullmatch(canonical)
    ):
        raise YahooSymbolError(f"invalid Yahoo Finance symbol: {raw!r}")
    return canonical


def resolve_yahoo_symbols(symbols: Sequence[str]) -> tuple[str, ...]:
    """Resolve symbols in order and reject empty or duplicate canonical forms."""
    resolved = tuple(resolve_yahoo_symbol(symbol) for symbol in symbols)
    if not resolved:
        raise YahooSymbolError("at least one Yahoo Finance symbol is required")
    seen: set[str] = set()
    duplicates: list[str] = []
    for symbol in resolved:
        if symbol in seen and symbol not in duplicates:
            duplicates.append(symbol)
        seen.add(symbol)
    if duplicates:
        raise YahooSymbolError(
            "symbols must be unique after Yahoo Finance resolution: "
            + ", ".join(duplicates)
        )
    return resolved
