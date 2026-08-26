"""Canonical Phase 0 fixtures for Validation Team contract tests."""

from __future__ import annotations

from datetime import date

from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    ExperimentSpec,
    FrozenHypothesis,
    MarketDataRequest,
    ParameterVariantSpec,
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
EXPECTED_SPEC_HASH = "fe1f4d46294459ba446474acfa9bd369d3508b913212a0dcd92109334dd6f456"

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
    benchmark="SPY",
    supporting_evidence=("evidence.momentum_literature.summary",),
)

EXPECTED_EXPERIMENT_SPEC = ExperimentSpec(
    experiment_id="validation-momentum-sp500-v1",
    hypothesis_id=FROZEN_HYPOTHESIS.hypothesis_id,
    hypothesis_version=FROZEN_HYPOTHESIS.hypothesis_version,
    universe=FROZEN_HYPOTHESIS.universe,
    benchmark=FROZEN_HYPOTHESIS.benchmark,
    market_data=MarketDataRequest(
        test_start_date=date(2021, 1, 4),
        test_end_date=date(2024, 12, 31),
        date_selection_rationale="Uses four completed calendar years after the selected hypothesis was frozen.",
        warmup_trading_days=126,
        auto_adjust=True,
        actions=False,
        repair=False,
        prepost=False,
    ),
    strategy_code=MOMENTUM_STRATEGY_CODE,
    strategy_code_hash=EXPECTED_STRATEGY_CODE_HASH,
    baseline_parameters=FROZEN_HYPOTHESIS.parameters,
    parameter_variants=(
        ParameterVariantSpec(
            variant_id="lookback_63",
            parameters={
                "lookback_trading_days": ScalarParameter(
                    value=63,
                    description="Lookback window used to calculate momentum.",
                    unit="trading_days",
                )
            },
            rationale="Tests sensitivity to a shorter intermediate momentum horizon.",
        ),
    ),
    transaction_cost_variants=(
        CostVariantSpec(
            variant_id="cost_20bps",
            transaction_cost_bps=20,
            rationale="Tests performance under a higher all-in transaction-cost assumption.",
        ),
    ),
    execution_delay_variants=(
        DelayVariantSpec(
            variant_id="delay_1d",
            execution_delay_trading_days=1,
            rationale="Tests one additional trading-day delay between signal and fill.",
        ),
    ),
    subperiods=(
        SubperiodSpec(
            subperiod_id="2021_2022",
            start_date=date(2021, 1, 4),
            end_date=date(2022, 12, 30),
            rationale="First half of the declared test window.",
        ),
        SubperiodSpec(
            subperiod_id="2023_2024",
            start_date=date(2023, 1, 3),
            end_date=date(2024, 12, 31),
            rationale="Second half of the declared test window.",
        ),
    ),
    portfolio=PortfolioSpec(
        initial_capital=100_000,
        position_sizing="equal_weight",
        max_positions=3,
        fill_timing="next_day_open",
        transaction_cost_bps=10,
    ),
    engine_version="validation-engine-v1",
    spec_hash=EXPECTED_SPEC_HASH,
)

assert strategy_code_digest(MOMENTUM_STRATEGY_CODE) == EXPECTED_STRATEGY_CODE_HASH
