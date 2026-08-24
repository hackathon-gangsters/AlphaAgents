"""LangChain tools for strategy planning and backtesting.

plan_strategy generates signal code via K2 Think, validates, and dry-runs it.
run_backtest executes the backtest engine and returns the full payload.
"""

from __future__ import annotations

import datetime
import json
import logging

import pandas as pd
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from alpha_agents.agent import gemini_compat  # noqa: F401  (applies patch on import)
from alpha_agents.backtest.engine import BacktestEngine
from alpha_agents.backtest.models import FillTiming, StrategyConfig
from alpha_agents.backtest.results import build_backtest_payload
from alpha_agents.config import (
    GEMINI_API_KEY,
    GEMINI_BASE_URL,
    GEMINI_MODEL,
    GEMINI_TIMEOUT,
)
from alpha_agents.data.query import DataQueryWrapper

logger = logging.getLogger(__name__)


@tool
def plan_strategy(
    entry_rule: str,
    exit_rule: str,
    start_date: str,
    end_date: str,
    symbols: list[str] | None = None,
    sector: str | None = None,
    industry: str | None = None,
    max_positions: int = 10,
    fill_timing: str = "next_day_open",
    trading_fee_pct: float = 0.001,
) -> str:
    """Generate, validate, and dry-run a trading strategy before backtesting.

    Resolves the stock universe, calls K2 Think to generate a signal function
    from the entry/exit rules, validates the code in a safety sandbox, and
    dry-runs it on sample data. Returns the full config and generated code
    for user review. Call this before run_backtest.

    Args:
        entry_rule: Natural language description of the entry rule.
        exit_rule: Natural language description of the exit rule.
        start_date: Backtest start date in YYYY-MM-DD format.
        end_date: Backtest end date in YYYY-MM-DD format.
        symbols: Optional explicit list of ticker symbols (e.g. ["AAPL", "MSFT"]).
        sector: Optional exact sector name to resolve symbols from.
        industry: Optional partial industry match to resolve symbols from.
        max_positions: Maximum concurrent open positions (default 10).
        fill_timing: "next_day_open" or "same_day_close" (default "next_day_open").
        trading_fee_pct: Round-trip trading fee as decimal (default 0.001 = 10 bps).
    """
    from alpha_agents.backtest.codegen import generate_strategy_code

    q = DataQueryWrapper()
    logger.info(
        "plan_strategy called with symbols: %s, sector: %s, industry: %s",
        symbols,
        sector,
        industry,
    )

    cleaned_symbols = [s.strip() for s in (symbols or []) if s and s.strip()]
    if cleaned_symbols:
        resolved = cleaned_symbols
    else:
        if not any([sector, industry]):
            raise ValueError(
                "Provide either symbols or at least one filter: sector or industry."
            )
        resolved = q.search_symbols(sector=sector, industry=industry)

    if not resolved:
        raise ValueError("No symbols matched the provided filters.")

    sample_data = _load_sample(q, resolved[0], start_date, end_date)

    llm = ChatOpenAI(
        api_key=GEMINI_API_KEY,
        base_url=GEMINI_BASE_URL,
        model=GEMINI_MODEL,
        timeout=GEMINI_TIMEOUT,
        max_retries=2,
    )

    logger.info("Generating strategy code with LLM: %s", llm)
    generated_code = generate_strategy_code(
        llm,
        entry_rule,
        exit_rule,
        sample_data=sample_data,
    )

    return json.dumps(
        {
            "status": "validated",
            "config": {
                "universe": resolved,
                "startDate": start_date,
                "endDate": end_date,
                "entryRule": entry_rule,
                "exitRule": exit_rule,
                "maxPositions": max_positions,
                "fillTiming": fill_timing,
                "tradingFeePct": trading_fee_pct,
                "symbolCount": len(resolved),
            },
            "generatedCode": generated_code,
            "preview": (
                f"Strategy validated. {len(resolved)} symbols, "
                f"{start_date} to {end_date}. Code dry-run passed."
            ),
        }
    )


@tool
def run_backtest(
    start_date: str,
    end_date: str,
    symbols: list[str],
    entry_rule: str = "",
    exit_rule: str = "",
    generated_code: str = "",
    max_positions: int = 10,
    fill_timing: str = "next_day_open",
    trading_fee_pct: float = 0.001,
) -> str:
    """Execute a backtest and return the full results payload.

    Call plan_strategy first to validate the configuration. This tool
    runs the backtest engine and returns metrics, equity curve, drawdown,
    trades, and strategy explanation. The entry_rule, exit_rule, and
    generated_code are optional — the system will auto-fill them from the
    last strategy plan if omitted.

    Args:
        start_date: Backtest start date in YYYY-MM-DD format.
        end_date: Backtest end date in YYYY-MM-DD format.
        symbols: List of ticker symbols to backtest on.
        entry_rule: Natural language description of the entry rule (auto-filled if omitted).
        exit_rule: Natural language description of the exit rule (auto-filled if omitted).
        generated_code: Python function source for generate_signals() (auto-filled if omitted).
        max_positions: Maximum concurrent open positions (default 10).
        fill_timing: "next_day_open" or "same_day_close" (default "next_day_open").
        trading_fee_pct: Round-trip trading fee as decimal (default 0.001 = 10 bps).
    """
    logger.info("Running backtest with %s symbols", len(symbols))
    config = StrategyConfig(
        universe=symbols,
        start_date=datetime.date.fromisoformat(start_date),
        end_date=datetime.date.fromisoformat(end_date),
        entry_rule=entry_rule,
        exit_rule=exit_rule,
        max_positions=max_positions,
        fill_timing=FillTiming(fill_timing),
        trading_fee_pct=trading_fee_pct,
        generated_code=generated_code,
    )

    engine = BacktestEngine()
    result = engine.run(config)
    payload = build_backtest_payload(result)
    return json.dumps(payload)


def _load_sample(
    q: DataQueryWrapper,
    symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame | None:
    """Load a small data slice for dry-run validation with real data."""
    bars = q.get_bars([symbol], start_date, end_date)
    if bars.empty:
        return None
    return bars.head(100).copy().reset_index(drop=True)
