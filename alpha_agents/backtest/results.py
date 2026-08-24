"""Convert BacktestResult to the frontend BacktestPayload dict."""

from __future__ import annotations

from alpha_agents.backtest.models import BacktestMetrics, BacktestResult


def build_backtest_payload(result: BacktestResult) -> dict:
    """Map BacktestResult to the shape expected by frontend BacktestPayload."""
    return {
        "metrics": _format_metrics(result.metrics),
        "equityCurve": [
            {"label": p.date.isoformat(), "value": p.value} for p in result.equity_curve
        ],
        "drawdownSeries": [
            {"label": p.date.isoformat(), "value": p.value}
            for p in result.drawdown_series
        ],
        "trades": [
            {
                "symbol": t.symbol,
                "side": t.side.value,
                "entryDate": t.entry_date.isoformat(),
                "exitDate": t.exit_date.isoformat(),
                "entryPrice": t.entry_price,
                "exitPrice": t.exit_price,
                "holdingDays": t.holding_days,
                "pnlPct": t.pnl_pct,
            }
            for t in result.trades
        ],
        "strategyConfig": _format_strategy_config(result),
        "explanation": _build_explanation(result),
    }


def _format_metrics(m: BacktestMetrics) -> list[dict[str, str]]:
    """Format typed metrics as [{label, value}] with human-readable strings."""
    return [
        {"label": "Total Return", "value": _fmt_pct(m.total_return_pct)},
        {"label": "CAGR", "value": _fmt_pct(m.cagr_pct)},
        {"label": "Max Drawdown", "value": _fmt_pct(m.max_drawdown_pct)},
        {"label": "Sharpe Ratio", "value": _fmt_ratio(m.sharpe_ratio)},
        {"label": "Sortino Ratio", "value": _fmt_ratio(m.sortino_ratio)},
        {"label": "Calmar Ratio", "value": _fmt_ratio(m.calmar_ratio)},
        {"label": "Win Rate", "value": _fmt_pct(m.win_rate_pct)},
        {"label": "Profit Factor", "value": _fmt_ratio(m.profit_factor)},
        {"label": "Trades", "value": str(m.num_trades)},
        {"label": "Avg Holding", "value": f"{m.avg_holding_days:.0f} days"},
    ]


def _format_strategy_config(result: BacktestResult) -> dict:
    """Build camelCase strategy config matching frontend StrategyConfig type."""
    cfg = result.config
    symbols = ", ".join(cfg.universe[:5])
    if len(cfg.universe) > 5:
        symbols += f" (+{len(cfg.universe) - 5} more)"

    return {
        "universe": f"{len(cfg.universe)} stocks: {symbols}",
        "startDate": cfg.start_date.isoformat(),
        "endDate": cfg.end_date.isoformat(),
        "entryRule": cfg.entry_rule,
        "exitRule": cfg.exit_rule,
        "positionSizing": cfg.position_sizing.value,
        "maxPositions": cfg.max_positions,
        "fillTiming": cfg.fill_timing.value,
        "tradingFeePct": cfg.trading_fee_pct,
    }


def _build_explanation(result: BacktestResult) -> list[str]:
    """Human-readable summary lines for the strategy."""
    cfg = result.config
    m = result.metrics
    return [
        f"Entry: {cfg.entry_rule}",
        f"Exit: {cfg.exit_rule}",
        f"Universe: {len(cfg.universe)} stocks",
        f"Period: {cfg.start_date.isoformat()} to {cfg.end_date.isoformat()}",
        f"Max positions: {cfg.max_positions}, sizing: {cfg.position_sizing.value}",
        f"Fill: {cfg.fill_timing.value}, fees: {cfg.trading_fee_pct * 100:.1f} bps round-trip",
        f"Result: {_fmt_pct(m.total_return_pct)} return, {m.num_trades} trades, {_fmt_pct(m.win_rate_pct)} win rate",
    ]


def _fmt_pct(value: float) -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.1f}%"


def _fmt_ratio(value: float) -> str:
    if value == float("inf"):
        return "∞"
    return f"{value:.2f}"
