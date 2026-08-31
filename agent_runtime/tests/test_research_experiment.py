"""Offline coverage for bounded, one-snapshot Research discovery execution."""

from __future__ import annotations

from datetime import date, timedelta

from agent_runtime.backtest import (
    BacktestEngine,
    InMemoryHistoricalDataProvider,
    MarketBar,
)
from agent_runtime.backtest.sandbox import StrategyExecutionError
from agent_runtime.workflow.research.experiment import DiscoveryExperimentRunner
from agent_runtime.workflow.research.models import (
    DiscoveryCandidateSpec,
    DiscoveryExperimentSpec,
)
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    MarketDataRequest,
    PortfolioSpec,
    ScalarParameter,
    SubperiodSpec,
)


STRATEGY_CODE = """\\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["lookback"]).gt(0)
"""


def _contains_key(value, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(
            _contains_key(item, key) for item in value.values()
        )
    if isinstance(value, list):
        return any(_contains_key(item, key) for item in value)
    return False


def _spec(
    *,
    candidate_ids: tuple[str, ...] = ("base",),
    universe: tuple[str, ...] = ("AAA", "BBB"),
    benchmark: str = "SPY",
) -> DiscoveryExperimentSpec:
    start = date(2024, 1, 2)
    end = date(2024, 1, 13)
    candidates = tuple(
        DiscoveryCandidateSpec(
            candidate_id=candidate_id,
            family_id="synthetic-family",
            family_hash="a" * 64,
            thesis_id="synthetic-thesis",
            parameter_set_id=("low", "base", "high")[index],
            universe=universe,
            benchmark=benchmark,
            parameters={
                "lookback": ScalarParameter(
                    value=index + 1,
                    description="Synthetic lookback.",
                )
            },
            strategy_code=STRATEGY_CODE,
            warmup_trading_days=0,
            max_positions=len(universe),
        )
        for index, candidate_id in enumerate(candidate_ids)
    )
    return DiscoveryExperimentSpec(
        campaign_id="research-discovery-synthetic",
        market_data=MarketDataRequest(
            test_start_date=start,
            test_end_date=end,
            date_selection_rationale="Synthetic completed discovery window.",
            warmup_trading_days=0,
            auto_adjust=True,
            actions=False,
            repair=False,
            prepost=False,
        ),
        subperiods=tuple(
            SubperiodSpec(
                subperiod_id=f"period-{index + 1}",
                start_date=start + timedelta(days=index * 3),
                end_date=start + timedelta(days=index * 3 + 2),
                rationale="Synthetic consecutive discovery subperiod.",
            )
            for index in range(4)
        ),
        candidates=candidates,
        portfolio=PortfolioSpec(
            initial_capital=1_000,
            position_sizing="equal_weight",
            max_positions=len(universe),
            fill_timing="next_day_open",
            transaction_cost_bps=10,
        ),
        cost_stress=CostVariantSpec(
            variant_id="cost_20bps",
            transaction_cost_bps=20,
            rationale="Fixed discovery transaction-cost stress.",
        ),
        delay_stress=DelayVariantSpec(
            variant_id="delay_1d",
            execution_delay_trading_days=1,
            rationale="Fixed discovery execution-delay stress.",
        ),
    )


def _bars(symbols: tuple[str, ...] = ("AAA", "BBB", "SPY")) -> list[MarketBar]:
    start = date(2024, 1, 2)
    return [
        MarketBar(
            symbol=symbol,
            date=start + timedelta(days=index),
            open=100 + index + offset,
            high=101 + index + offset,
            low=99 + index + offset,
            close=100 + index + offset,
            adj_close=100 + index + offset,
            volume=1_000,
        )
        for offset, symbol in enumerate(symbols)
        for index in range(12)
    ]


class RecordingEngine(BacktestEngine):
    def __init__(self) -> None:
        super().__init__()
        self.snapshots = []
        self.configs = []
        self.results = []

    def run_from_snapshot(self, config, strategy_code, snapshot):
        self.snapshots.append(snapshot)
        self.configs.append(config)
        result = super().run_from_snapshot(config, strategy_code, snapshot)
        self.results.append(result)
        return result


def test_discovery_runner_reuses_one_snapshot_and_persists_compact_summaries():
    provider = InMemoryHistoricalDataProvider(_bars())
    engine = RecordingEngine()
    runner = DiscoveryExperimentRunner(provider, engine_factory=lambda: engine)

    result = runner.run(_spec(candidate_ids=("low", "base", "high")))

    assert provider.fetch_count == 1
    assert result.failure is None
    assert result.snapshot is not None
    assert len(result.benchmark) == 5
    assert len(result.candidates) == 3
    assert all(candidate.status == "COMPLETED" for candidate in result.candidates)
    assert all(item is engine.snapshots[0] for item in engine.snapshots)
    # One full-window benchmark + four benchmark subperiods, then seven runs
    # (baseline, two stresses, four subperiods) for every configuration.
    assert len(engine.snapshots) == 5 + 3 * 7
    assert {
        config.transaction_cost_bps
        for config in engine.configs
        if config.run_kind.value == "cost"
    } == {20}
    assert {
        config.execution_delay_trading_days
        for config in engine.configs
        if config.run_kind.value == "delay"
    } == {1}
    assert all(len(candidate.subperiods) == 4 for candidate in result.candidates)
    persisted = result.model_dump(mode="json")
    assert result.chart_data is not None
    assert {item.candidate_id for item in result.chart_data.candidates} == {
        "low", "base", "high"
    }
    assert {item.symbol for item in result.chart_data.benchmarks} == {"SPY"}
    baseline_results = {
        config.run_id.split(":")[-2]: engine_result
        for config, engine_result in zip(engine.configs, engine.results, strict=True)
        if config.run_kind.value == "baseline"
    }
    for chart in result.chart_data.candidates:
        baseline = baseline_results[chart.candidate_id]
        assert chart.equity_curve == baseline.equity_curve
        assert chart.drawdown_series == baseline.drawdown_series
    assert _contains_key(persisted, "equity_curve")
    assert not _contains_key(persisted, "portfolio_values")
    assert not _contains_key(persisted, "trades")


def test_discovery_runner_executes_the_canonical_sp500_index_benchmark():
    class RecordingProvider(InMemoryHistoricalDataProvider):
        def __init__(self, bars):
            super().__init__(bars)
            self.requested_symbols = ()

        def fetch(self, request, symbols):
            self.requested_symbols = tuple(symbols)
            return super().fetch(request, symbols)

    provider = RecordingProvider(_bars(("NVDA", "^GSPC")))
    runner = DiscoveryExperimentRunner(provider)

    result = runner.run(_spec(universe=("NVDA",), benchmark="^GSPC"))

    assert provider.requested_symbols == ("NVDA", "^GSPC")
    assert result.failure is None
    assert len(result.benchmark) == 5


def test_candidate_execution_failure_is_recorded_without_stopping_other_candidates():
    class SelectiveFailingEngine(RecordingEngine):
        def run_from_snapshot(self, config, strategy_code, snapshot):
            if config.run_id.endswith(":low:baseline"):
                raise StrategyExecutionError("synthetic invalid strategy output")
            return super().run_from_snapshot(config, strategy_code, snapshot)

    provider = InMemoryHistoricalDataProvider(_bars())
    runner = DiscoveryExperimentRunner(
        provider,
        engine_factory=SelectiveFailingEngine,
        max_attempts=2,
    )

    result = runner.run(_spec(candidate_ids=("low", "base")))

    failed, completed = result.candidates
    assert result.failure is None
    assert failed.status == "FAILED"
    assert failed.failure is not None
    assert failed.failure.error_type == "StrategyExecutionError"
    assert completed.status == "COMPLETED"
    assert provider.fetch_count == 1


def test_transient_candidate_execution_retry_reuses_the_acquired_snapshot():
    class FlakyEngine(RecordingEngine):
        def __init__(self) -> None:
            super().__init__()
            self.failures_remaining = 1

        def run_from_snapshot(self, config, strategy_code, snapshot):
            self.snapshots.append(snapshot)
            self.configs.append(config)
            if self.failures_remaining:
                self.failures_remaining -= 1
                raise TimeoutError("synthetic transient execution failure")
            return BacktestEngine.run_from_snapshot(
                self, config, strategy_code, snapshot
            )

    provider = InMemoryHistoricalDataProvider(_bars())
    engine = FlakyEngine()
    runner = DiscoveryExperimentRunner(
        provider,
        engine_factory=lambda: engine,
        max_attempts=2,
    )

    result = runner.run(_spec())

    assert result.candidates[0].status == "COMPLETED"
    assert provider.fetch_count == 1
    assert all(item is engine.snapshots[0] for item in engine.snapshots)
