"""Deterministic construction of the standard competition experiment spec."""

from __future__ import annotations

from datetime import date

from agent_runtime.backtest import ENGINE_VERSION
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    ExperimentSpec,
    FrozenHypothesis,
    MarketDataRequest,
    ParameterVariantSpec,
    PortfolioSpec,
    SubperiodSpec,
    strategy_code_digest,
)

_TEST_WINDOW_YEARS = 4
_INITIAL_CAPITAL = 100_000
_BASELINE_TRANSACTION_COST_BPS = 10
_STRESS_TRANSACTION_COST_BPS = 20
_EXECUTION_DELAY_TRADING_DAYS = 1


def build_standard_experiment_spec(
    hypothesis: FrozenHypothesis,
    as_of_date: date,
    *,
    parameter_variants: tuple[ParameterVariantSpec, ...] = (),
) -> ExperimentSpec:
    """Build one fully frozen experiment without model planning.

    The dated window contains the four complete calendar years before the
    persisted ``as_of_date``.  All other testing choices are competition
    defaults, so no agent can alter the protocol after the strategy is frozen.
    Research-origin callers may supply already-preregistered parameter variants;
    direct Validation jobs retain the empty default and their existing hashes.
    """
    if as_of_date > date.today():
        raise ValueError("as_of_date cannot be in the future")

    start_year = as_of_date.year - _TEST_WINDOW_YEARS
    end_year = as_of_date.year - 1
    test_start_date = date(start_year, 1, 1)
    test_end_date = date(end_year, 12, 31)
    first_subperiod_end_year = start_year + (_TEST_WINDOW_YEARS // 2) - 1
    second_subperiod_start_year = first_subperiod_end_year + 1

    return ExperimentSpec(
        experiment_id=(
            f"validation-{hypothesis.hypothesis_id}-"
            f"{hypothesis.hypothesis_version}-{start_year}-{end_year}"
        ),
        hypothesis_id=hypothesis.hypothesis_id,
        hypothesis_version=hypothesis.hypothesis_version,
        universe=hypothesis.universe,
        benchmark=hypothesis.benchmark,
        market_data=MarketDataRequest(
            test_start_date=test_start_date,
            test_end_date=test_end_date,
            date_selection_rationale=(
                "Standard competition policy: four complete calendar years "
                "preceding the validation job's as_of_date."
            ),
            warmup_trading_days=hypothesis.warmup_trading_days,
            auto_adjust=True,
            actions=False,
            repair=False,
            prepost=False,
        ),
        strategy_code=hypothesis.strategy_code,
        strategy_code_hash=strategy_code_digest(hypothesis.strategy_code),
        baseline_parameters=hypothesis.parameters,
        parameter_variants=parameter_variants,
        transaction_cost_variants=(
            CostVariantSpec(
                variant_id="cost_20bps",
                transaction_cost_bps=_STRESS_TRANSACTION_COST_BPS,
                rationale="Standard competition transaction-cost stress test.",
            ),
        ),
        execution_delay_variants=(
            DelayVariantSpec(
                variant_id="delay_1d",
                execution_delay_trading_days=_EXECUTION_DELAY_TRADING_DAYS,
                rationale="Standard competition one-trading-day execution delay.",
            ),
        ),
        subperiods=(
            SubperiodSpec(
                subperiod_id=f"{start_year}_{first_subperiod_end_year}",
                start_date=test_start_date,
                end_date=date(first_subperiod_end_year, 12, 31),
                rationale="First half of the standard four-year test window.",
            ),
            SubperiodSpec(
                subperiod_id=f"{second_subperiod_start_year}_{end_year}",
                start_date=date(second_subperiod_start_year, 1, 1),
                end_date=test_end_date,
                rationale="Second half of the standard four-year test window.",
            ),
        ),
        portfolio=PortfolioSpec(
            initial_capital=_INITIAL_CAPITAL,
            position_sizing="equal_weight",
            max_positions=hypothesis.max_positions,
            fill_timing="next_day_open",
            transaction_cost_bps=_BASELINE_TRANSACTION_COST_BPS,
            allow_short=False,
        ),
        engine_version=ENGINE_VERSION,
    )
