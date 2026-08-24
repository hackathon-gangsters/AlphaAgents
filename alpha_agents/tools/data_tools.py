"""LangChain tools for data exploration.

These are registered with the agent's tool list. When K2 calls them,
LangChain dispatches automatically.

The get_price_summary tool returns the full DataExplorationPayload as
JSON so K2 can produce structured output via response_format.
"""

from __future__ import annotations

import json

from langchain_core.tools import tool

from alpha_agents.data.query import DataQueryWrapper


@tool
def get_available_filters() -> str:
    """Get all available sectors and industries for filtering stocks.

    Call this first to discover valid filter values before searching
    for symbols.
    """
    q = DataQueryWrapper()
    return json.dumps(
        {
            "sectors": q.get_sectors(),
            "industries": q.get_industries(),
        }
    )


@tool
def get_symbols(
    sector: str | None = None,
    industry: str | None = None,
    name_search: str | None = None,
) -> str:
    """Search S&P 500 stocks by sector, industry, or company name.

    At least one filter must be provided. Filters are AND-combined.
    Use get_available_filters first to discover valid sector/industry values.

    Args:
        sector: Exact sector name (e.g. "Information Technology").
        industry: Partial industry match (e.g. "Semiconductor").
        name_search: Partial company name or ticker match (e.g. "Apple" or "AAPL").
    """
    q = DataQueryWrapper()
    symbols = q.search_symbols(
        sector=sector,
        industry=industry,
        name_search=name_search,
    )
    return json.dumps(
        {
            "filters": {
                "sector": sector,
                "industry": industry,
                "name_search": name_search,
            },
            "count": len(symbols),
            "symbols": symbols,
        }
    )


@tool
def get_price_summary(
    start_date: str,
    end_date: str,
    symbols: list[str] | None = None,
    sector: str | None = None,
    industry: str | None = None,
    name_search: str | None = None,
) -> str:
    """Pull daily OHLCV price data for the selected universe and date range,
    then compute summary statistics.

    Returns the full structured payload as JSON including metrics,
    price trends, returns distribution, volatility series, and top movers.

    Args:
        start_date: Start date in YYYY-MM-DD format.
        end_date: End date in YYYY-MM-DD format.
        symbols: Optional list of ticker symbols (e.g. ["AAPL", "MSFT"]).
            If provided, explicit symbols take precedence over filters.
        sector: Optional exact sector name.
        industry: Optional partial industry match.
        name_search: Optional partial company or ticker match.
    """
    q = DataQueryWrapper()
    cleaned_symbols = [s.strip() for s in (symbols or []) if s and s.strip()]
    if cleaned_symbols:
        resolved_symbols = cleaned_symbols
    else:
        if not any([sector, industry, name_search]):
            raise ValueError(
                "Provide either symbols or at least one filter: sector, industry, or name_search."
            )
        resolved_symbols = q.search_symbols(
            sector=sector,
            industry=industry,
            name_search=name_search,
        )

    if not resolved_symbols:
        raise ValueError("No symbols matched the provided selectors.")

    df = q.get_bars(resolved_symbols, start_date, end_date)
    payload = q.compute_exploration_payload(df)
    return json.dumps(payload)
