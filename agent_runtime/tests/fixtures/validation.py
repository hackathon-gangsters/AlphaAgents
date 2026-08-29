"""Canonical Phase 0 fixtures for Validation Team contract tests."""

from __future__ import annotations

from datetime import date

from agent_runtime.backtest.models import LiquidityModelSpec
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    ExperimentSpec,
    FrozenHypothesis,
    LiquidityVariantSpec,
    MarketDataRequest,
    PortfolioSpec,
    ScalarParameter,
    SubperiodSpec,
    strategy_code_digest,
)

MOMENTUM_STRATEGY_CODE = """\
def generate_signals(data, parameters):
    lookback = parameters["lookback_trading_days"]
    rank = data["close"].pct_change(lookback).rank(pct=True)
    return rank.ge(parameters["entry_percentile"])
"""

# Golden values make unintended changes to canonical serialization visible.
EXPECTED_STRATEGY_CODE_HASH = (
    "67f6505de385cbb3fd1ffcd3eb585b3b1bad0535a070413bd1424588e1417694"
)
EXPECTED_SPEC_HASH = "832c9440d20602f741f78679029abf06b27f1c40649db8a56e365f929456621c"

FROZEN_HYPOTHESIS = FrozenHypothesis(
    hypothesis_id="momentum-sp500-v1",
    hypothesis_version=1,
    thesis="Intermediate-horizon price momentum persists among liquid US equities.",
    rationale="The strategy tests whether cross-sectional momentum remains useful after explicit trading costs.",
    universe=("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"),
    signal_description="126-trading-day adjusted-close momentum ranked cross-sectionally.",
    entry_rule="Buy symbols at or above the configured momentum percentile on the next trading day open.",
    exit_rule="Exit a position when its momentum rank falls below the configured percentile.",
    holding_period="Rebalanced daily while the entry condition remains true.",
    parameters={
        "lookback_trading_days": ScalarParameter(
            value=126,
            description="Lookback window used to calculate momentum.",
            unit="trading_days",
        ),
        "entry_percentile": ScalarParameter(
            value=0.8,
            description="Minimum cross-sectional momentum percentile for entry.",
        ),
    },
    strategy_code=MOMENTUM_STRATEGY_CODE,
    warmup_trading_days=126,
    max_positions=3,
    benchmark="SPY",
    supporting_evidence=("evidence.momentum_literature.summary",),
)

EXPECTED_EXPERIMENT_SPEC = ExperimentSpec(
    experiment_id="validation-momentum-sp500-v1-1-2021-2024",
    hypothesis_id=FROZEN_HYPOTHESIS.hypothesis_id,
    hypothesis_version=FROZEN_HYPOTHESIS.hypothesis_version,
    universe=FROZEN_HYPOTHESIS.universe,
    benchmark=FROZEN_HYPOTHESIS.benchmark,
    market_data=MarketDataRequest(
        test_start_date=date(2021, 1, 1),
        test_end_date=date(2024, 12, 31),
        date_selection_rationale=(
            "Standard competition policy: four complete calendar years "
            "preceding the validation job's as_of_date."
        ),
        warmup_trading_days=126,
        auto_adjust=True,
        actions=False,
        repair=False,
        prepost=False,
    ),
    strategy_code=MOMENTUM_STRATEGY_CODE,
    strategy_code_hash=EXPECTED_STRATEGY_CODE_HASH,
    baseline_parameters=FROZEN_HYPOTHESIS.parameters,
    transaction_cost_variants=(
        CostVariantSpec(
            variant_id="cost_20bps",
            transaction_cost_bps=20,
            rationale="Standard competition transaction-cost stress test.",
        ),
    ),
    execution_delay_variants=(
        DelayVariantSpec(
            variant_id="delay_1d",
            execution_delay_trading_days=1,
            rationale="Standard competition one-trading-day execution delay.",
        ),
    ),
    liquidity_variants=(
        LiquidityVariantSpec(
            variant_id="liquidity_2x",
            liquidity_model=LiquidityModelSpec(
                lookback_trading_days=20,
                spread_multiplier=2.0,
                impact_coefficient=2.0,
                max_participation_rate=0.10,
            ),
            rationale=(
                "Standard competition stress with twice the modeled daily-OHLCV "
                "spread and market-impact assumptions."
            ),
        ),
    ),
    subperiods=(
        SubperiodSpec(
            subperiod_id="2021_2022",
            start_date=date(2021, 1, 1),
            end_date=date(2022, 12, 31),
            rationale="First half of the standard four-year test window.",
        ),
        SubperiodSpec(
            subperiod_id="2023_2024",
            start_date=date(2023, 1, 1),
            end_date=date(2024, 12, 31),
            rationale="Second half of the standard four-year test window.",
        ),
    ),
    portfolio=PortfolioSpec(
        initial_capital=100_000,
        position_sizing="equal_weight",
        max_positions=3,
        fill_timing="next_day_open",
        transaction_cost_bps=10,
        liquidity_model=LiquidityModelSpec(
            lookback_trading_days=20,
            spread_multiplier=1.0,
            impact_coefficient=1.0,
            max_participation_rate=0.10,
        ),
    ),
    engine_version="validation-engine-v2",
)

assert strategy_code_digest(MOMENTUM_STRATEGY_CODE) == EXPECTED_STRATEGY_CODE_HASH
