"""Deterministic post-backtest analysis executors.

These four functions run automatically after every backtest — no LLM involved.
Each reads DataFrames directly from the AnalysisStore, computes analysis using
pandas/numpy, writes results back, and returns a compact AnalysisArtifact.

``run_core_analysis_pipeline`` calls all four in sequence.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from alpha_agents.analysis.models import (
    AnalysisArtifact,
    ArtifactOutput,
    ArtifactProvenance,
    ArtifactSummary,
    Claim,
    ClaimSupport,
    TableOutputPreview,
)
from alpha_agents.analysis.store import AnalysisStore

logger = logging.getLogger(__name__)

STORE_PREVIEW_ROWS = 5


def _preview(df: pd.DataFrame) -> TableOutputPreview:
    return TableOutputPreview(
        columns=list(df.columns),
        rows=df.head(STORE_PREVIEW_ROWS).to_dict(orient="records"),
    )


# ------------------------------------------------------------------
# 1. Performance Attribution
# ------------------------------------------------------------------


def run_performance_attribution(store: AnalysisStore) -> AnalysisArtifact:
    """Where did returns come from? Symbol-level PnL decomposition."""
    aid = store.next_artifact_id()
    trades = store.get_table("trades")
    equity = store.get_table("equity_curve")

    if trades is None or equity is None or trades.empty:
        return _empty_artifact(aid, "performance_attribution")

    pnl_by_symbol = (
        trades.groupby("symbol")["pnl_pct"]
        .sum()
        .reset_index()
        .rename(columns={"pnl_pct": "total_pnl_pct"})
        .sort_values("total_pnl_pct", ascending=False)
    )
    store.put_table("pnl_by_symbol", pnl_by_symbol)

    total_pnl = pnl_by_symbol["total_pnl_pct"].sum()
    top_n = min(5, len(pnl_by_symbol))
    top_contribution = (
        pnl_by_symbol.head(top_n)["total_pnl_pct"].sum() / total_pnl * 100
        if total_pnl != 0
        else 0.0
    )
    store.put_metric("top5_contribution_pct", round(top_contribution, 1))

    trade_counts = trades.groupby("symbol").size().reset_index(name="trade_count")
    store.put_table("trade_counts_by_symbol", trade_counts)

    winners = trades[trades["pnl_pct"] > 0]
    losers = trades[trades["pnl_pct"] <= 0]
    avg_win = float(winners["pnl_pct"].mean()) if not winners.empty else 0.0
    avg_loss = float(losers["pnl_pct"].mean()) if not losers.empty else 0.0
    store.put_metric("avg_win_pct", round(avg_win, 2))
    store.put_metric("avg_loss_pct", round(avg_loss, 2))

    pnl_chart = pnl_by_symbol.head(15).copy()
    chart_spec = {
        "chartType": "waterfall",
        "title": "PnL Contribution by Symbol",
        "xKey": "label",
        "yKey": "value",
        "data": [
            {"label": row["symbol"], "value": round(row["total_pnl_pct"], 2)}
            for _, row in pnl_chart.iterrows()
        ],
    }
    store.put_chart("pnl_waterfall", chart_spec)

    bullets = [
        f"{len(pnl_by_symbol)} symbols traded.",
        f"Top {top_n} symbols contributed {top_contribution:.0f}% of total PnL.",
        f"Average winning trade: {avg_win:+.2f}%. Average losing trade: {avg_loss:+.2f}%.",
    ]
    claims = [
        Claim(
            text=f"Top {top_n} symbols contributed {top_contribution:.0f}% of total PnL.",
            support=[
                ClaimSupport(
                    kind="scalar",
                    label="top5_contribution_pct",
                    value=round(top_contribution, 1),
                )
            ],
            refs=["pnl_by_symbol", "pnl_waterfall"],
        ),
    ]

    return AnalysisArtifact(
        artifact_id=aid,
        task_type="performance_attribution",
        title="Performance Attribution",
        question="Where did strategy returns come from?",
        summary=ArtifactSummary(
            summary_bullets=bullets,
            claims=claims,
            refs=["pnl_by_symbol", "pnl_waterfall", "trade_counts_by_symbol"],
        ),
        outputs=[
            ArtifactOutput(
                kind="table",
                label="PnL by Symbol",
                dataRef="pnl_by_symbol",
                preview=_preview(pnl_by_symbol),
            ),
            ArtifactOutput(
                kind="table",
                label="Trade Counts by Symbol",
                dataRef="trade_counts_by_symbol",
                preview=_preview(trade_counts),
            ),
            ArtifactOutput(
                kind="chart",
                label="PnL Waterfall",
                chartRef="pnl_waterfall",
                chartType="waterfall",
            ),
        ],
        assumptions=["PnL is per-trade percentage, not dollar-weighted"],
        limitations=["No benchmark decomposition (alpha vs beta)"],
        provenance=ArtifactProvenance(
            tool_calls=[
                "put_table#pnl_by_symbol",
                "put_table#trade_counts_by_symbol",
                "put_chart#pnl_waterfall",
            ]
        ),
    )


# ------------------------------------------------------------------
# 2. Drawdown Analysis
# ------------------------------------------------------------------


def run_drawdown_analysis(store: AnalysisStore) -> AnalysisArtifact:
    """What caused major loss episodes? How severe and how long?"""
    aid = store.next_artifact_id()
    dd_series = store.get_table("drawdown_series")
    equity = store.get_table("equity_curve")

    if dd_series is None or equity is None or dd_series.empty:
        return _empty_artifact(aid, "drawdown_analysis")

    dd = dd_series.copy()
    dd["date"] = pd.to_datetime(dd["date"])

    in_drawdown = dd["value"] < 0
    dd["episode"] = (~in_drawdown).cumsum()
    dd_episodes = dd[in_drawdown].copy()

    if dd_episodes.empty:
        store.put_metric("max_drawdown_duration_days", 0)
        store.put_metric("num_drawdown_episodes", 0)
        return AnalysisArtifact(
            artifact_id=aid,
            task_type="drawdown_analysis",
            title="Drawdown Analysis",
            question="What caused major drawdowns?",
            summary=ArtifactSummary(
                summary_bullets=["No drawdown episodes detected."],
                claims=[],
            ),
        )

    episodes = []
    for ep_id, group in dd_episodes.groupby("episode"):
        episodes.append(
            {
                "episode": int(ep_id),
                "start": group["date"].iloc[0],
                "trough_date": group.loc[group["value"].idxmin(), "date"],
                "end": group["date"].iloc[-1],
                "max_dd_pct": round(float(group["value"].min()) * 100, 2),
                "duration_days": (group["date"].iloc[-1] - group["date"].iloc[0]).days,
            }
        )

    ep_df = pd.DataFrame(episodes).sort_values("max_dd_pct")
    for col in ("start", "trough_date", "end"):
        ep_df[col] = ep_df[col].astype(str)
    store.put_table("drawdown_events", ep_df)

    max_duration = int(ep_df["duration_days"].max())
    avg_duration = round(float(ep_df["duration_days"].mean()), 1)
    worst_dd = float(ep_df["max_dd_pct"].min())
    store.put_metric("max_drawdown_duration_days", max_duration)
    store.put_metric("avg_drawdown_duration_days", avg_duration)
    store.put_metric("num_drawdown_episodes", len(episodes))

    chart_spec = {
        "chartType": "area",
        "title": "Underwater Curve",
        "xKey": "label",
        "yKey": "value",
        "data": [
            {"label": str(row["date"]), "value": round(float(row["value"]) * 100, 2)}
            for _, row in dd.iterrows()
        ],
    }
    store.put_chart("underwater_chart", chart_spec)

    bullets = [
        f"{len(episodes)} drawdown episode(s) detected.",
        f"Worst drawdown: {worst_dd:.2f}%.",
        f"Longest episode: {max_duration} days. Average: {avg_duration:.0f} days.",
    ]
    claims = [
        Claim(
            text=f"Worst drawdown was {worst_dd:.2f}%.",
            support=[ClaimSupport(kind="scalar", label="worst_dd_pct", value=worst_dd)],
            refs=["drawdown_events", "underwater_chart"],
        ),
    ]

    return AnalysisArtifact(
        artifact_id=aid,
        task_type="drawdown_analysis",
        title="Drawdown Analysis",
        question="What caused major drawdowns?",
        summary=ArtifactSummary(
            summary_bullets=bullets,
            claims=claims,
            refs=["drawdown_events", "underwater_chart"],
        ),
        outputs=[
            ArtifactOutput(
                kind="table",
                label="Drawdown Events",
                dataRef="drawdown_events",
                preview=_preview(ep_df),
            ),
            ArtifactOutput(
                kind="chart",
                label="Underwater Curve",
                chartRef="underwater_chart",
                chartType="area",
            ),
        ],
        assumptions=[
            "Drawdown measured from equity curve peaks",
            "Episodes defined by consecutive negative drawdown",
        ],
        limitations=["No per-position attribution during drawdowns"],
        provenance=ArtifactProvenance(
            tool_calls=["put_table#drawdown_events", "put_chart#underwater_chart"]
        ),
    )


# ------------------------------------------------------------------
# 3. Transaction Cost Sensitivity
# ------------------------------------------------------------------

_COST_LEVELS_BPS = [0, 5, 10, 25, 50, 100]


def run_transaction_cost_sensitivity(store: AnalysisStore) -> AnalysisArtifact:
    """Does the edge survive real trading costs? At what cost does it break even?"""
    aid = store.next_artifact_id()
    trades = store.get_table("trades")
    equity = store.get_table("equity_curve")

    if trades is None or equity is None or trades.empty:
        return _empty_artifact(aid, "transaction_cost_sensitivity")

    original_fee = store.get_metric("trading_fee_pct")
    if original_fee is None:
        original_fee = 0.001

    gross_pnl_per_trade = trades["pnl_pct"].values
    num_trades = len(trades)

    eq_vals = equity["value"].values
    days = len(eq_vals)
    years = max(days / 252, 1 / 252)
    annualized_turnover = num_trades / years

    rows = []
    for bps in _COST_LEVELS_BPS:
        fee = bps / 10_000
        cost_per_trade = fee * 2
        adjusted_pnl = gross_pnl_per_trade - (cost_per_trade * 100)
        net_return = float(adjusted_pnl.sum())
        rows.append(
            {
                "cost_bps": bps,
                "net_return_pct": round(net_return, 2),
            }
        )

    cost_df = pd.DataFrame(rows)
    store.put_table("cost_sensitivity", cost_df)

    breakeven_bps = None
    for i in range(len(rows) - 1):
        if rows[i]["net_return_pct"] >= 0 and rows[i + 1]["net_return_pct"] < 0:
            r0, r1 = rows[i]["net_return_pct"], rows[i + 1]["net_return_pct"]
            c0, c1 = rows[i]["cost_bps"], rows[i + 1]["cost_bps"]
            if r0 != r1:
                breakeven_bps = round(c0 + (c1 - c0) * r0 / (r0 - r1), 1)
            break
    if breakeven_bps is None and rows[-1]["net_return_pct"] >= 0:
        breakeven_bps = float(_COST_LEVELS_BPS[-1])

    store.put_metric(
        "breakeven_cost_bps", breakeven_bps if breakeven_bps is not None else -1
    )
    store.put_metric("annualized_turnover", round(annualized_turnover, 1))

    chart_spec = {
        "chartType": "line",
        "title": "Net Return vs Transaction Cost",
        "xKey": "label",
        "yKey": "value",
        "data": [
            {"label": f"{r['cost_bps']} bps", "value": r["net_return_pct"]}
            for r in rows
        ],
    }
    store.put_chart("cost_sensitivity_chart", chart_spec)

    be_str = (
        f"{breakeven_bps:.0f} bps"
        if breakeven_bps is not None and breakeven_bps >= 0
        else "beyond tested range"
    )
    bullets = [
        f"Strategy tested at {len(_COST_LEVELS_BPS)} cost levels (0–{_COST_LEVELS_BPS[-1]} bps).",
        f"Break-even cost: {be_str}.",
        f"Annualized turnover: {annualized_turnover:.0f} round-trips/year.",
    ]
    claims = [
        Claim(
            text=f"Break-even transaction cost is {be_str}.",
            support=[
                ClaimSupport(
                    kind="scalar", label="breakeven_cost_bps", value=breakeven_bps
                )
            ],
            refs=["cost_sensitivity", "cost_sensitivity_chart"],
        ),
    ]

    return AnalysisArtifact(
        artifact_id=aid,
        task_type="transaction_cost_sensitivity",
        title="Transaction Cost Sensitivity",
        question="Does the edge survive real trading costs?",
        summary=ArtifactSummary(
            summary_bullets=bullets,
            claims=claims,
            refs=["cost_sensitivity", "cost_sensitivity_chart"],
        ),
        outputs=[
            ArtifactOutput(
                kind="table",
                label="Cost Sensitivity",
                dataRef="cost_sensitivity",
                preview=_preview(cost_df),
            ),
            ArtifactOutput(
                kind="chart",
                label="Cost Sensitivity Chart",
                chartRef="cost_sensitivity_chart",
                chartType="line",
            ),
        ],
        assumptions=[
            "Costs applied as round-trip per trade",
            "Gross PnL subtracted linearly (no compounding)",
        ],
        limitations=["Does not model market impact or slippage beyond flat bps"],
        provenance=ArtifactProvenance(
            tool_calls=[
                "put_table#cost_sensitivity",
                "put_chart#cost_sensitivity_chart",
            ]
        ),
    )


# ------------------------------------------------------------------
# 4. Robustness / Parameter Sensitivity
# ------------------------------------------------------------------

_SUBPERIOD_COUNT = 3


def run_robustness_check(store: AnalysisStore) -> AnalysisArtifact:
    """Is performance stable across time or concentrated in a narrow window?"""
    aid = store.next_artifact_id()
    equity = store.get_table("equity_curve")

    if equity is None or equity.empty:
        return _empty_artifact(aid, "robustness")

    eq = equity.copy()
    eq["date"] = pd.to_datetime(eq["date"])
    eq = eq.sort_values("date").reset_index(drop=True)
    eq["daily_return"] = eq["value"].pct_change()

    n = len(eq)
    chunk = max(n // _SUBPERIOD_COUNT, 2)
    subperiods = []
    for i in range(0, n, chunk):
        segment = eq.iloc[i : i + chunk]
        if len(segment) < 2:
            continue
        rets = segment["daily_return"].dropna()
        mean_r = float(rets.mean())
        std_r = float(rets.std()) if len(rets) > 1 else 0.0
        sharpe = mean_r / std_r * np.sqrt(252) if std_r > 0 else 0.0
        total_ret = (segment["value"].iloc[-1] / segment["value"].iloc[0] - 1) * 100
        subperiods.append(
            {
                "period": f"{segment['date'].iloc[0].date()} to {segment['date'].iloc[-1].date()}",
                "total_return_pct": round(float(total_ret), 2),
                "sharpe_ratio": round(float(sharpe), 2),
                "num_days": len(segment),
            }
        )

    sp_df = (
        pd.DataFrame(subperiods)
        if subperiods
        else pd.DataFrame(
            columns=["period", "total_return_pct", "sharpe_ratio", "num_days"]
        )
    )
    store.put_table("subperiod_metrics", sp_df)

    window = min(60, n // 2)
    if window >= 2:
        rolling_sharpe = (
            eq["daily_return"]
            .rolling(window)
            .apply(
                lambda x: x.mean() / x.std() * np.sqrt(252) if x.std() > 0 else 0.0,
                raw=True,
            )
        )
        rs_df = pd.DataFrame(
            {"date": eq["date"].astype(str), "rolling_sharpe": rolling_sharpe.round(2)}
        ).dropna()
        store.put_table("rolling_sharpe", rs_df)

        chart_spec = {
            "chartType": "line",
            "title": f"Rolling {window}-day Sharpe Ratio",
            "xKey": "label",
            "yKey": "value",
            "data": [
                {"label": row["date"], "value": row["rolling_sharpe"]}
                for _, row in rs_df.iterrows()
            ],
        }
        store.put_chart("rolling_sharpe_chart", chart_spec)

    sharpe_values = (
        sp_df["sharpe_ratio"].values
        if "sharpe_ratio" in sp_df.columns
        else np.array([])
    )
    sharpe_mean = float(sharpe_values.mean()) if len(sharpe_values) > 0 else 0.0
    sharpe_std = float(sharpe_values.std()) if len(sharpe_values) > 1 else 0.0
    sharpe_cv = round(sharpe_std / abs(sharpe_mean), 2) if sharpe_mean != 0 else 0.0
    worst_sub_sharpe = (
        round(float(sharpe_values.min()), 2) if len(sharpe_values) > 0 else 0.0
    )

    store.put_metric("sharpe_cv", sharpe_cv)
    store.put_metric("worst_subperiod_sharpe", worst_sub_sharpe)

    bullets = [
        f"Backtest split into {len(subperiods)} sub-periods.",
        f"Sub-period Sharpe range: {worst_sub_sharpe:.2f} to {float(sharpe_values.max()):.2f}.",
        f"Sharpe coefficient of variation: {sharpe_cv:.2f} (lower = more stable).",
    ]
    claims = [
        Claim(
            text=f"Sharpe CV is {sharpe_cv:.2f} across {len(subperiods)} sub-periods.",
            support=[ClaimSupport(kind="scalar", label="sharpe_cv", value=sharpe_cv)],
            refs=["subperiod_metrics"],
        ),
    ]

    outputs = [
        ArtifactOutput(
            kind="table",
            label="Sub-period Metrics",
            dataRef="subperiod_metrics",
            preview=_preview(sp_df),
        ),
    ]
    if store.get_chart("rolling_sharpe_chart"):
        outputs.append(
            ArtifactOutput(
                kind="chart",
                label="Rolling Sharpe",
                chartRef="rolling_sharpe_chart",
                chartType="line",
            ),
        )

    refs = ["subperiod_metrics"]
    provenance_calls = ["put_table#subperiod_metrics"]
    if store.get_chart("rolling_sharpe_chart"):
        refs.append("rolling_sharpe_chart")
        provenance_calls.append("put_chart#rolling_sharpe_chart")

    plausibility = []
    if sharpe_cv > 2.0:
        plausibility.append(
            f"Sharpe CV of {sharpe_cv:.2f} is very high — performance may be regime-dependent"
        )
    if worst_sub_sharpe < -1.0:
        plausibility.append(
            f"Worst sub-period Sharpe of {worst_sub_sharpe:.2f} suggests severe underperformance in some windows"
        )

    return AnalysisArtifact(
        artifact_id=aid,
        task_type="robustness",
        title="Robustness Check",
        question="Is performance stable or concentrated in a narrow window?",
        summary=ArtifactSummary(
            summary_bullets=bullets,
            claims=claims,
            refs=refs,
            plausibility_flags=plausibility,
        ),
        outputs=outputs,
        assumptions=[
            "Sub-periods are equal-length time chunks",
            "Rolling Sharpe uses 60-day window or half the data",
        ],
        limitations=["No parameter sensitivity analysis (strategy params not varied)"],
        provenance=ArtifactProvenance(tool_calls=provenance_calls),
    )


# ------------------------------------------------------------------
# Pipeline entry point
# ------------------------------------------------------------------


def run_core_analysis_pipeline(store: AnalysisStore) -> None:
    """Run all 4 core analysis tasks and store their artifacts.

    Called automatically after ``seed_from_backtest``.  No LLM involved.
    """
    for executor in (
        run_performance_attribution,
        run_drawdown_analysis,
        run_transaction_cost_sensitivity,
        run_robustness_check,
    ):
        try:
            artifact = executor(store)
            store.put_artifact(artifact)
            logger.info(
                "Core task %s complete: %s", artifact.task_type, artifact.artifact_id
            )
        except Exception:
            name = getattr(executor, "__name__", repr(executor))
            logger.exception("Core task %s failed", name)


def _empty_artifact(artifact_id: str, task_type: str) -> AnalysisArtifact:
    return AnalysisArtifact(
        artifact_id=artifact_id,
        task_type=task_type,
        title=f"{task_type} (no data)",
        question="",
        summary=ArtifactSummary(
            summary_bullets=["Insufficient data to run this analysis."],
            claims=[],
        ),
    )
