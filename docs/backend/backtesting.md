# Backtesting

The backtest subsystem translates natural-language rules into a constrained `generate_signals(data)` function, then simulates a daily long/short portfolio from local price data.

## Strategy contract

`StrategyConfig` records universe, dates, entry/exit rule text, position sizing, maximum positions, fill timing, fee, and generated Python. A signal function must accept exactly one DataFrame and return a `pd.Series` of the same length containing only `BUY`, `SELL`, `SHORT`, `COVER`, or `HOLD`.

`plan_strategy` uses the configured Gemini-compatible model to generate code, AST-validates it, dry-runs it on real sample bars (or a synthetic 100-row sample), and retries up to three times. `run_backtest` builds a config and calls `BacktestEngine.run`.

> `run_backtest` itself does not retain a prior plan or auto-fill omitted rule/code values, despite its tool description saying it does. Its caller must pass the generated code.

## Simulation

The engine loads OHLCV bars for the requested universe, executes the code separately for each symbol, and walks the union of trading dates in order. It begins with $100,000.

1. On each date, it closes shorts on `COVER` and longs on `SELL`.
2. It then opens shorts on `SHORT` and longs on `BUY`, subject to `max_positions`.
3. It marks all open positions using that date's adjusted close and records equity.
4. It force-closes anything remaining at the final adjusted close.

`same_day_close` fills at adjusted close. `next_day_open` fills at the next available date's open, falling back to current adjusted close on the final date. The configured fee is split equally between entry and exit. Completed trades record percent PnL and calendar-day holding length.

## Sizing and metrics

Only `equal_weight` is implemented: target allocation is portfolio value divided by `max_positions`, capped by cash. `inverse_volatility` is an enum value but currently raises `NotImplementedError` when used.

The result contains equity/drawdown time series, completed trades, and total return, CAGR, maximum drawdown, Sharpe, Sortino, Calmar, win rate, profit factor, trade count, and average holding days. Returns are computed from recorded daily equity and annualized at 252 days; no risk-free rate is applied.

`build_backtest_payload()` maps this result to the frontend's camelCase metrics, series, trades, human-readable config, and explanation.

## Safety boundary

Generated code is parsed before execution. Imports, named dangerous calls, and direct access to listed OS/network modules are rejected; execution receives only pandas, NumPy, injected data, and an allowlist of builtins. This is a guardrail in the application process, not an OS/process isolation boundary. Treat model-generated code as untrusted and do not use it as a multi-tenant sandbox.

## Known limits / TODO

- Validation can enable a frozen daily-OHLCV spread/impact proxy, but the
  general engine defaults to no liquidity model. The proxy cannot reproduce
  intraday quotes, order-book depth, queue position, partial fills, or multi-day
  execution; orders above 10% of lagged ADV are unsupported.
- No borrow availability or borrow-cost model; Validation is long-only.
- No dividends, corporate actions, benchmark, leverage/margin model, or order queue.
- Short-sale cash accounting is simplified; validate economics before using results operationally.
- Signals can react to same-day adjusted close while `next_day_open` fills, which avoids one direct fill look-ahead but does not establish a full timestamp/data-availability model.
- Inputs lack domain validation for date order, positive `max_positions`, fee bounds, or universe membership.
- Metric return begins at the first recorded equity point, not explicitly at initial capital.
