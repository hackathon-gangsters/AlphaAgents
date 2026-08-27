"""Phase 2 tests for deterministic validation experiment execution."""

from __future__ import annotations

from datetime import date

import pytest

from agent_runtime.backtest import (
    BacktestEngine,
    InMemoryHistoricalDataProvider,
    MarketBar,
    TransientMarketDataAcquisitionError,
)
from agent_runtime.tests.fixtures.validation import MOMENTUM_STRATEGY_CODE
from agent_runtime.workflow.validation.experiment import (
    ExperimentIdentityError,
    ValidationExperimentRunner,
)
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    ExperimentSpec,
    MarketDataRequest,
    ParameterVariantSpec,
    PortfolioSpec,
    ScalarParameter,
    SubperiodSpec,
    strategy_code_digest,
)

BUY_AND_HOLD_CODE = """\
def generate_signals(data, parameters):
    signals = pd.Series(False, index=data.index)
    if len(signals):
        signals.iloc[0] = True
    return signals
"""


def _spec(*, experiment_id: str = "phase-2-synthetic") -> ExperimentSpec:
    return ExperimentSpec(
        experiment_id=experiment_id,
        hypothesis_id="synthetic-hypothesis",
        hypothesis_version=1,
        universe=("AAA", "BBB"),
        benchmark="SPY",
        market_data=MarketDataRequest(
            test_start_date=date(2024, 1, 2),
            test_end_date=date(2024, 1, 12),
            date_selection_rationale="Synthetic completed test window.",
            warmup_trading_days=0,
            auto_adjust=True,
            actions=False,
            repair=False,
            prepost=False,
        ),
        strategy_code=BUY_AND_HOLD_CODE,
        strategy_code_hash=strategy_code_digest(BUY_AND_HOLD_CODE),
        baseline_parameters={
            "lookback": ScalarParameter(
                value=2, description="Synthetic parameter used by a variant."
            )
        },
        parameter_variants=(
            ParameterVariantSpec(
                variant_id="lookback_3",
                parameters={
                    "lookback": ScalarParameter(
                        value=3, description="Alternative synthetic parameter."
                    )
                },
                rationale="Exercises the frozen parameter-variant path.",
            ),
        ),
        transaction_cost_variants=(
            CostVariantSpec(
                variant_id="cost_20bps",
                transaction_cost_bps=20,
                rationale="Exercises a higher cost rerun.",
            ),
        ),
        execution_delay_variants=(
            DelayVariantSpec(
                variant_id="delay_1d",
                execution_delay_trading_days=1,
                rationale="Exercises an additional delay rerun.",
            ),
        ),
        subperiods=(
            SubperiodSpec(
                subperiod_id="first_week",
                start_date=date(2024, 1, 2),
                end_date=date(2024, 1, 8),
                rationale="Exercises execution over a frozen subperiod.",
            ),
        ),
        portfolio=PortfolioSpec(
            initial_capital=1_000,
            position_sizing="equal_weight",
            max_positions=2,
            fill_timing="next_day_open",
            transaction_cost_bps=10,
        ),
        engine_version="validation-engine-v1",
    )


def _bars() -> list[MarketBar]:
    days = (
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 4),
        date(2024, 1, 5),
        date(2024, 1, 8),
        date(2024, 1, 9),
        date(2024, 1, 10),
        date(2024, 1, 11),
        date(2024, 1, 12),
    )
    prices = {
        "AAA": (100, 101, 103, 104, 106, 105, 107, 109, 110),
        "BBB": (100, 99, 101, 102, 100, 103, 104, 106, 108),
        "SPY": (100, 100, 102, 101, 103, 104, 105, 106, 107),
    }
    return [
        MarketBar(
            symbol=symbol,
            date=day,
            open=price,
            high=price + 1,
            low=price - 1,
            close=price,
            adj_close=price,
            volume=1_000,
        )
        for symbol, values in prices.items()
        for day, price in zip(days, values, strict=True)
    ]


class RecordingEngine(BacktestEngine):
    def __init__(self) -> None:
        super().__init__()
        self.snapshots = []

    def run_from_snapshot(self, config, strategy_code, snapshot):
        self.snapshots.append(snapshot)
        return super().run_from_snapshot(config, strategy_code, snapshot)


def test_runner_uses_one_snapshot_for_baseline_benchmark_and_every_variant():
    provider = InMemoryHistoricalDataProvider(_bars())
    engine = RecordingEngine()
    runner = ValidationExperimentRunner(provider, engine_factory=lambda: engine)

    result = runner.run(_spec())

    assert result.status == "completed"
    assert provider.fetch_count == 1
    assert result.data_snapshot is not None
    assert result.completed_runs is not None
    assert result.evidence is not None
    assert len(engine.snapshots) == 6
    assert all(item is engine.snapshots[0] for item in engine.snapshots)
    assert result.evidence.experiment.data_hash == result.data_snapshot.data_hash
    assert result.completed_runs.benchmark.metrics.num_trades == 1
    assert len(result.completed_runs.parameter_variants) == 1
    assert len(result.completed_runs.transaction_cost_variants) == 1
    assert len(result.completed_runs.execution_delay_variants) == 1
    assert len(result.completed_runs.subperiods) == 1
    assert (
        result.completed_runs.subperiods[0].result.config.market_data
        != _spec().market_data
    )
    assert result.evidence.performance.metrics.excess_return_pct == pytest.approx(
        result.completed_runs.baseline.metrics.total_return_pct
        - result.completed_runs.benchmark.metrics.total_return_pct
    )
    assert len(result.evidence.performance.cumulative_returns) == 9
    assert len(result.evidence.risk.drawdown_series) == 9
    assert result.attempt_history[-1].status == "succeeded"
    assert type(result).model_validate_json(result.model_dump_json()) == result


def test_runner_reuses_completed_result_and_rejects_experiment_id_hash_collision():
    provider = InMemoryHistoricalDataProvider(_bars())
    runner = ValidationExperimentRunner(provider)
    spec = _spec()

    first = runner.run(spec)
    second = runner.run(spec)

    assert first is second
    assert provider.fetch_count == 1
    collision = _spec(experiment_id=spec.experiment_id).model_copy(
        update={
            "strategy_code": MOMENTUM_STRATEGY_CODE,
            "strategy_code_hash": strategy_code_digest(MOMENTUM_STRATEGY_CODE),
            "spec_hash": None,
        }
    )
    with pytest.raises(ExperimentIdentityError, match="different spec_hash"):
        runner.run(collision)


class FlakyEngine(RecordingEngine):
    def __init__(self) -> None:
        super().__init__()
        self.failures_remaining = 1

    def run_from_snapshot(self, config, strategy_code, snapshot):
        self.snapshots.append(snapshot)
        if self.failures_remaining:
            self.failures_remaining -= 1
            raise TimeoutError("simulated worker timeout")
        return BacktestEngine.run_from_snapshot(self, config, strategy_code, snapshot)


def test_transient_execution_retry_reuses_the_same_snapshot_and_spec_hash():
    provider = InMemoryHistoricalDataProvider(_bars())
    engine = FlakyEngine()
    runner = ValidationExperimentRunner(provider, engine_factory=lambda: engine)
    spec = _spec()

    result = runner.run(spec)

    assert result.status == "completed"
    assert provider.fetch_count == 1
    assert [attempt.status for attempt in result.attempt_history] == [
        "succeeded",
        "failed",
        "succeeded",
    ]
    assert result.spec_hash == spec.spec_hash
    assert all(item is engine.snapshots[0] for item in engine.snapshots)


class AlwaysFailingEngine(BacktestEngine):
    def run_from_snapshot(self, config, strategy_code, snapshot):
        raise TimeoutError("simulated persistent worker timeout")


def test_exhausted_execution_retries_return_no_partial_core_evidence():
    runner = ValidationExperimentRunner(
        InMemoryHistoricalDataProvider(_bars()),
        engine_factory=AlwaysFailingEngine,
    )

    result = runner.run(_spec())

    assert result.status == "insufficient_evidence"
    assert result.data_snapshot is not None
    assert result.completed_runs is None
    assert result.evidence is None
    assert result.failure is not None
    assert result.failure.stage == "execution"
    assert len([a for a in result.attempt_history if a.phase == "execution"]) == 3


def test_missing_required_coverage_returns_structured_insufficient_evidence():
    provider = InMemoryHistoricalDataProvider(
        [bar for bar in _bars() if bar.symbol != "SPY"]
    )
    runner = ValidationExperimentRunner(provider)

    result = runner.run(_spec())

    assert result.status == "insufficient_evidence"
    assert result.data_snapshot is None
    assert result.failure is not None
    assert result.failure.stage == "acquisition"
    assert result.failure.error_type == "MarketDataCoverageError"
    assert provider.fetch_count == 1


def test_transient_acquisition_retry_uses_the_configured_separate_budget():
    base_provider = InMemoryHistoricalDataProvider(_bars())
    snapshot = base_provider.fetch(
        _spec().market_data,
        ("AAA", "BBB", "SPY"),
    )

    class FlakyProvider:
        def __init__(self) -> None:
            self.fetch_count = 0

        def fetch(self, request, symbols):
            del request, symbols
            self.fetch_count += 1
            if self.fetch_count == 1:
                raise TransientMarketDataAcquisitionError("temporary Yahoo timeout")
            return snapshot

    provider = FlakyProvider()
    runner = ValidationExperimentRunner(
        provider,
        max_attempts=1,
        max_acquisition_attempts=2,
    )

    result = runner.run(_spec(experiment_id="phase-8-acquisition-retry"))

    assert result.status == "completed"
    assert provider.fetch_count == 2
    assert [attempt.status for attempt in result.attempt_history] == [
        "failed",
        "succeeded",
        "succeeded",
    ]
    assert result.attempt_history[-1].phase == "execution"
    assert result.data_snapshot is not None
    assert result.evidence is not None
    assert result.evidence.experiment.data_hash == result.data_snapshot.data_hash
