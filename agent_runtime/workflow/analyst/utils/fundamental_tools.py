"""Deterministic Yahoo Finance tools for the Fundamental Analyst subagent."""

from __future__ import annotations

import logging
from typing import Any, Literal

import pandas as pd
import yfinance as yf

from agent_runtime.backtest.symbols import YahooSymbolError, resolve_yahoo_symbol

logger = logging.getLogger(__name__)

SOURCE = "Yahoo Finance via yfinance"

_OVERVIEW_FIELDS = (
    "longName",
    "sector",
    "industry",
    "country",
    "website",
    "fullTimeEmployees",
    "longBusinessSummary",
    # Valuation
    "marketCap",
    "enterpriseValue",
    "trailingPE",
    "forwardPE",
    "pegRatio",
    "priceToBook",
    "priceToSalesTrailing12Months",
    "enterpriseToEbitda",
    "enterpriseToRevenue",
    # Per-share
    "trailingEps",
    "forwardEps",
    "bookValue",
    # Dividends
    "dividendYield",
    "dividendRate",
    "payoutRatio",
    # Risk
    "beta",
    # Price range
    "fiftyTwoWeekHigh",
    "fiftyTwoWeekLow",
    "fiftyDayAverage",
    "twoHundredDayAverage",
    # Income & cash
    "totalRevenue",
    "grossProfits",
    "ebitda",
    "netIncomeToCommon",
    "freeCashflow",
    # Margins & returns
    "grossMargins",
    "operatingMargins",
    "profitMargins",
    "returnOnEquity",
    "returnOnAssets",
    # Balance sheet
    "totalCash",
    "totalDebt",
    "debtToEquity",
    "currentRatio",
    "quickRatio",
    # Share data
    "sharesOutstanding",
    "floatShares",
)

_NUMERIC_OVERVIEW_FIELDS = frozenset(
    {
        "marketCap", "enterpriseValue", "trailingPE", "forwardPE", "pegRatio",
        "priceToBook", "priceToSalesTrailing12Months", "enterpriseToEbitda",
        "enterpriseToRevenue", "trailingEps", "forwardEps", "bookValue",
        "dividendYield", "dividendRate", "payoutRatio", "beta",
        "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "fiftyDayAverage", "twoHundredDayAverage",
        "totalRevenue", "grossProfits", "ebitda", "netIncomeToCommon", "freeCashflow",
        "grossMargins", "operatingMargins", "profitMargins",
        "returnOnEquity", "returnOnAssets",
        "totalCash", "totalDebt", "debtToEquity", "currentRatio", "quickRatio",
        "sharesOutstanding", "floatShares",
    }
)


# ── Helpers ──────────────────────────────────────────────────────────────────


def _error(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"status": "error", "error": {"code": code, "message": message}, **details}


def _normalise_ticker(ticker: str) -> str | dict[str, Any]:
    if not isinstance(ticker, str) or not ticker.strip():
        return _error("ticker_required", "Provide a non-empty ticker symbol.")
    try:
        return resolve_yahoo_symbol(ticker)
    except YahooSymbolError as error:
        return _error("invalid_symbol", str(error))


def _safe_float(value: Any, digits: int = 4) -> float | None:
    try:
        f = float(value)
        return None if pd.isna(f) else round(f, digits)
    except (TypeError, ValueError):
        return None


def _pct(value: Any, digits: int = 2) -> float | None:
    """Convert a decimal ratio (e.g. 0.23) to a percentage (23.0)."""
    f = _safe_float(value, digits + 2)
    return None if f is None else round(f * 100, digits)


def _df_to_result(df: pd.DataFrame, ticker: str, freq: str) -> dict[str, Any]:
    columns = [
        str(c.date()) if hasattr(c, "date") else str(c) for c in df.columns
    ]
    return {
        "status": "ok",
        "ticker": ticker,
        "freq": freq,
        "source": SOURCE,
        "periods": columns,
        "data_csv": df.to_csv(),
    }


def _first_val(df: pd.DataFrame, *row_keys: str) -> float | None:
    """Return the most-recent (first column) value for the first matching row key."""
    for key in row_keys:
        if key in df.index:
            series = df.loc[key].dropna()
            if not series.empty:
                return _safe_float(series.iloc[0])
    return None


# ── Public tools ─────────────────────────────────────────────────────────────


def get_company_overview(ticker: str) -> dict[str, Any]:
    """Get company profile and key financial metrics from Yahoo Finance.

    Returns sector, industry, market cap, valuation multiples (P/E, P/B,
    EV/EBITDA), margins, return ratios, debt ratios, and free cash flow
    sourced from yf.Ticker(ticker).info.

    Args:
        ticker: Yahoo Finance ticker symbol (e.g. "AAPL", "MSFT", "BTC-USD").
    """
    resolved = _normalise_ticker(ticker)
    if isinstance(resolved, dict):
        return resolved

    try:
        info: dict[str, Any] = yf.Ticker(resolved).info or {}
    except Exception as exc:
        return _error("fetch_failed", f"yfinance raised an error for '{resolved}': {exc}")

    if not info or info.get("quoteType") is None:
        return _error(
            "ticker_not_found",
            f"No data found for '{resolved}'. Verify it is a valid Yahoo Finance symbol.",
        )

    data: dict[str, Any] = {}
    for key in _OVERVIEW_FIELDS:
        val = info.get(key)
        if key in _NUMERIC_OVERVIEW_FIELDS:
            data[key] = _safe_float(val)
        else:
            data[key] = val

    return {"status": "ok", "ticker": resolved, "source": SOURCE, "overview": data}


def get_income_statement(
    ticker: str,
    freq: Literal["quarterly", "annual"] = "quarterly",
) -> dict[str, Any]:
    """Fetch income statement data from Yahoo Finance.

    Returns revenue, gross profit, operating income, net income, EPS, EBIT,
    EBITDA, and more as a CSV matrix (rows = line items, columns = periods).

    Args:
        ticker: Yahoo Finance ticker symbol.
        freq: "quarterly" (last 4 quarters via .quarterly_income_stmt) or
              "annual" (last 4 fiscal years via .income_stmt).
    """
    resolved = _normalise_ticker(ticker)
    if isinstance(resolved, dict):
        return resolved

    try:
        t = yf.Ticker(resolved)
        df: pd.DataFrame = (
            t.quarterly_income_stmt if freq == "quarterly" else t.income_stmt
        )
    except Exception as exc:
        return _error("fetch_failed", f"yfinance raised an error for '{resolved}': {exc}")

    if df is None or df.empty:
        return _error("no_data", f"No {freq} income statement available for '{resolved}'.")

    return _df_to_result(df, resolved, freq)


def get_balance_sheet(
    ticker: str,
    freq: Literal["quarterly", "annual"] = "quarterly",
) -> dict[str, Any]:
    """Fetch balance sheet data from Yahoo Finance.

    Returns total assets, liabilities, equity, cash, total debt, and more
    as a CSV matrix (rows = line items, columns = periods).

    Args:
        ticker: Yahoo Finance ticker symbol.
        freq: "quarterly" (.quarterly_balance_sheet) or "annual" (.balance_sheet).
    """
    resolved = _normalise_ticker(ticker)
    if isinstance(resolved, dict):
        return resolved

    try:
        t = yf.Ticker(resolved)
        df: pd.DataFrame = (
            t.quarterly_balance_sheet if freq == "quarterly" else t.balance_sheet
        )
    except Exception as exc:
        return _error("fetch_failed", f"yfinance raised an error for '{resolved}': {exc}")

    if df is None or df.empty:
        return _error("no_data", f"No {freq} balance sheet available for '{resolved}'.")

    return _df_to_result(df, resolved, freq)


def get_cash_flow(
    ticker: str,
    freq: Literal["quarterly", "annual"] = "quarterly",
) -> dict[str, Any]:
    """Fetch cash flow statement data from Yahoo Finance.

    Returns operating, investing, and financing cash flows, capital expenditures,
    and free cash flow as a CSV matrix (rows = line items, columns = periods).

    Args:
        ticker: Yahoo Finance ticker symbol.
        freq: "quarterly" (.quarterly_cashflow) or "annual" (.cashflow).
    """
    resolved = _normalise_ticker(ticker)
    if isinstance(resolved, dict):
        return resolved

    try:
        t = yf.Ticker(resolved)
        df: pd.DataFrame = (
            t.quarterly_cashflow if freq == "quarterly" else t.cashflow
        )
    except Exception as exc:
        return _error("fetch_failed", f"yfinance raised an error for '{resolved}': {exc}")

    if df is None or df.empty:
        return _error("no_data", f"No {freq} cash flow statement available for '{resolved}'.")

    return _df_to_result(df, resolved, freq)


def get_derived_fundamentals(ticker: str) -> dict[str, Any]:
    """Compute derived fundamental metrics from Yahoo Finance data.

    Calculates and returns:
    - Revenue growth: QoQ and YoY (from quarterly income statement)
    - Margins: gross, operating, net (TTM from info + latest quarter)
    - Leverage: debt-to-equity, debt-to-assets, current ratio, quick ratio,
      interest coverage ratio (EBIT / interest expense)
    - Free cash flow: FCF TTM, latest quarter FCF, FCF yield (FCF / market cap)
    - ROIC-like measures: ROE, ROA, and simplified ROIC
      (annualised NOPAT / invested capital)
    - Valuation ratios: trailing P/E, forward P/E, PEG, P/B, P/S,
      EV/EBITDA, EV/Revenue, market cap, enterprise value

    Args:
        ticker: Yahoo Finance ticker symbol.
    """
    resolved = _normalise_ticker(ticker)
    if isinstance(resolved, dict):
        return resolved

    try:
        t = yf.Ticker(resolved)
        info: dict[str, Any] = t.info or {}
        income_q: pd.DataFrame = t.quarterly_income_stmt
        balance_q: pd.DataFrame = t.quarterly_balance_sheet
        cashflow_q: pd.DataFrame = t.quarterly_cashflow
    except Exception as exc:
        return _error("fetch_failed", f"yfinance raised an error for '{resolved}': {exc}")

    metrics: dict[str, Any] = {}
    errors: list[str] = []

    # ── Revenue growth ────────────────────────────────────────────────────
    try:
        if income_q is not None and not income_q.empty and "Total Revenue" in income_q.index:
            rev = income_q.loc["Total Revenue"].dropna().sort_index()  # oldest → newest
            metrics["latest_quarterly_revenue"] = _safe_float(rev.iloc[-1])
            if len(rev) >= 2:
                metrics["revenue_growth_qoq_pct"] = round(
                    float(rev.iloc[-1] / rev.iloc[-2] - 1) * 100, 2
                )
            if len(rev) >= 4:
                metrics["revenue_growth_yoy_pct"] = round(
                    float(rev.iloc[-1] / rev.iloc[-4] - 1) * 100, 2
                )
    except Exception as exc:
        errors.append(f"revenue_growth: {exc}")

    # ── Margins ───────────────────────────────────────────────────────────
    try:
        metrics["gross_margin_ttm_pct"] = _pct(info.get("grossMargins"))
        metrics["operating_margin_ttm_pct"] = _pct(info.get("operatingMargins"))
        metrics["net_margin_ttm_pct"] = _pct(info.get("profitMargins"))

        if income_q is not None and not income_q.empty:
            rev_latest = _first_val(income_q, "Total Revenue")
            gp_latest = _first_val(income_q, "Gross Profit")
            ni_latest = _first_val(income_q, "Net Income")
            oi_latest = _first_val(income_q, "Operating Income", "EBIT")
            if rev_latest:
                if gp_latest is not None:
                    metrics["gross_margin_latest_q_pct"] = round(gp_latest / rev_latest * 100, 2)
                if oi_latest is not None:
                    metrics["operating_margin_latest_q_pct"] = round(oi_latest / rev_latest * 100, 2)
                if ni_latest is not None:
                    metrics["net_margin_latest_q_pct"] = round(ni_latest / rev_latest * 100, 2)
    except Exception as exc:
        errors.append(f"margins: {exc}")

    # ── Leverage ──────────────────────────────────────────────────────────
    try:
        metrics["debt_to_equity"] = _safe_float(info.get("debtToEquity"))
        metrics["current_ratio"] = _safe_float(info.get("currentRatio"))
        metrics["quick_ratio"] = _safe_float(info.get("quickRatio"))

        if balance_q is not None and not balance_q.empty:
            total_assets = _first_val(balance_q, "Total Assets")
            total_debt = _first_val(
                balance_q, "Total Debt", "Long Term Debt", "Long Term Debt And Capital Lease Obligation"
            )
            if total_assets and total_debt is not None:
                metrics["debt_to_assets"] = round(total_debt / total_assets, 4)

        if income_q is not None and not income_q.empty:
            ebit = _first_val(income_q, "EBIT", "Operating Income")
            interest = _first_val(income_q, "Interest Expense", "Net Interest Income")
            if ebit is not None and interest is not None and interest != 0:
                metrics["interest_coverage_ratio"] = round(ebit / abs(interest), 2)
    except Exception as exc:
        errors.append(f"leverage: {exc}")

    # ── Free cash flow ────────────────────────────────────────────────────
    try:
        metrics["free_cash_flow_ttm"] = _safe_float(info.get("freeCashflow"))

        if cashflow_q is not None and not cashflow_q.empty:
            ocf = _first_val(
                cashflow_q,
                "Operating Cash Flow",
                "Cash Flow From Continuing Operating Activities",
                "Total Cash From Operating Activities",
            )
            capex = _first_val(
                cashflow_q,
                "Capital Expenditure",
                "Capital Expenditures",
                "Purchase Of Property Plant And Equipment",
            )
            if ocf is not None:
                metrics["operating_cash_flow_latest_q"] = round(ocf, 0)
            if ocf is not None and capex is not None:
                # capex is typically negative in yfinance
                metrics["fcf_latest_quarter"] = round(ocf + capex, 0)

        fcf_ttm = info.get("freeCashflow")
        market_cap = info.get("marketCap")
        if fcf_ttm and market_cap and market_cap > 0:
            metrics["fcf_yield_pct"] = round(float(fcf_ttm) / float(market_cap) * 100, 2)
    except Exception as exc:
        errors.append(f"free_cash_flow: {exc}")

    # ── ROIC-like measures ────────────────────────────────────────────────
    try:
        metrics["return_on_equity_pct"] = _pct(info.get("returnOnEquity"))
        metrics["return_on_assets_pct"] = _pct(info.get("returnOnAssets"))

        if income_q is not None and balance_q is not None:
            ebit_val = _first_val(income_q, "EBIT", "Operating Income")

            tax_rate = 0.21  # US corporate default
            if (
                "Tax Provision" in income_q.index
                and "Pretax Income" in income_q.index
            ):
                tax_prov = _first_val(income_q, "Tax Provision")
                pretax = _first_val(income_q, "Pretax Income")
                if tax_prov is not None and pretax and pretax != 0:
                    tax_rate = max(0.0, min(0.5, tax_prov / pretax))

            equity_val = _first_val(
                balance_q,
                "Stockholders Equity",
                "Total Equity Gross Minority Interest",
                "Common Stock Equity",
            )
            debt_val = _first_val(
                balance_q,
                "Total Debt",
                "Long Term Debt",
                "Long Term Debt And Capital Lease Obligation",
            ) or 0.0

            if ebit_val is not None and equity_val is not None:
                invested_capital = equity_val + debt_val
                if invested_capital > 0:
                    nopat = ebit_val * (1 - tax_rate)
                    metrics["roic_annualized_pct"] = round(
                        nopat * 4 / invested_capital * 100, 2
                    )
    except Exception as exc:
        errors.append(f"roic: {exc}")

    # ── Valuation ratios ──────────────────────────────────────────────────
    try:
        metrics["market_cap"] = _safe_float(info.get("marketCap"))
        metrics["enterprise_value"] = _safe_float(info.get("enterpriseValue"))
        metrics["pe_ratio_trailing"] = _safe_float(info.get("trailingPE"))
        metrics["pe_ratio_forward"] = _safe_float(info.get("forwardPE"))
        metrics["peg_ratio"] = _safe_float(info.get("pegRatio"))
        metrics["price_to_book"] = _safe_float(info.get("priceToBook"))
        metrics["price_to_sales_ttm"] = _safe_float(info.get("priceToSalesTrailing12Months"))
        metrics["ev_to_ebitda"] = _safe_float(info.get("enterpriseToEbitda"))
        metrics["ev_to_revenue"] = _safe_float(info.get("enterpriseToRevenue"))
    except Exception as exc:
        errors.append(f"valuation: {exc}")

    status = "partial" if errors else "ok"
    result: dict[str, Any] = {
        "status": status,
        "ticker": resolved,
        "source": SOURCE,
        "metrics": metrics,
    }
    if errors:
        result["computation_errors"] = errors
    return result
