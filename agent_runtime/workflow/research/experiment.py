"""Deterministic execution of a frozen Research discovery experiment.

Discovery is intentionally a narrow, tool-free boundary between preflight and
selection.  It acquires one older-data snapshot, runs every frozen candidate
against that same object, and persists only compact metrics and metadata.  It
does not call the Validation Team or any investigator.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from threading import RLock

from pydantic import ValidationError

from agent_runtime.backtest import (
    ENGINE_VERSION,
    BacktestEngine,
    FrozenBacktestConfig,
    HistoricalDataProvider,
    MarketDataSnapshot,
    RunKind,
    YFinanceDataProvider,
)
from agent_runtime.backtest.data import (
    MarketDataAcquisitionError,
    TransientMarketDataAcquisitionError,
)
from agent_runtime.backtest.sandbox import StrategyExecutionError
from agent_runtime.config import VALIDATION_ACQUISITION_MAX_ATTEMPTS
from agent_runtime.workflow.research.models import (
    DiscoveryBenchmarkChart,
    DiscoveryCandidateChart,
    DiscoveryCandidateResult,
    DiscoveryCandidateSpec,
    DiscoveryCandidateStatus,
    DiscoveryExperimentSpec,
    DiscoveryResult,
    DiscoveryRunSummary,
)
from agent_runtime.workflow.research.selection import add_selection_diagnostics
from agent_runtime.workflow.validation.models import (
    ExperimentFailure,
    MarketDataSnapshotMetadata,
)


MAX_EXECUTION_ATTEMPTS = 3

_BENCHMARK_STRATEGY_CODE = """\\
def generate_signals(data, parameters):
    signals = pd.Series(False, index=data.index)
    if len(signals):
        signals.iloc[0] = True
    return signals
"""


class DiscoveryExperimentSpecValidationError(ValueError):
    """A discovery specification cannot be run by this engine version."""


class DiscoveryExperimentIdentityError(ValueError):
    """A campaign ID was reused with a different frozen discovery spec."""


class DiscoveryMarketDataCoverageError(ValueError):
    """The one acquired snapshot cannot supply every frozen discovery run."""


def validate_discovery_experiment_spec(
    spec: DiscoveryExperimentSpec,
) -> DiscoveryExperimentSpec:
    """Revalidate canonical fields at the frozen specification boundary."""
    try:
        frozen = DiscoveryExperimentSpec.model_validate(spec.model_dump())
    except (AttributeError, ValidationError) as exc:
        raise DiscoveryExperimentSpecValidationError(
            f"Invalid frozen discovery specification: {exc}"
        ) from exc
    if frozen.engine_version != ENGINE_VERSION:
        raise DiscoveryExperimentSpecValidationError(
            "DiscoveryExperimentSpec engine_version is unsupported by this runner: "
            f"{frozen.engine_version!r}; expected {ENGINE_VERSION!r}."
        )
    return frozen


class DiscoveryExperimentRunner:
    """Execute a frozen discovery campaign with one shared market-data snapshot.

    Results are cached only within this runner.  Workflow orchestration will
    create a job-local runner in a later stage; the module-level helper below
    merely provides the direct execution surface used by this stage.
    """

    def __init__(
        self,
        provider: HistoricalDataProvider | None = None,
        *,
        engine_factory: Callable[[], BacktestEngine] = BacktestEngine,
        max_attempts: int = MAX_EXECUTION_ATTEMPTS,
        max_acquisition_attempts: int = VALIDATION_ACQUISITION_MAX_ATTEMPTS,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if max_acquisition_attempts < 1:
            raise ValueError("max_acquisition_attempts must be at least one")
        self._provider = provider or YFinanceDataProvider()
        self._engine_factory = engine_factory
        self._max_attempts = max_attempts
        self._max_acquisition_attempts = max_acquisition_attempts
        self._results: dict[str, DiscoveryResult] = {}
        self._lock = RLock()

    def run(self, spec: DiscoveryExperimentSpec) -> DiscoveryResult:
        """Run a frozen campaign once, preserving ID/hash idempotency."""
        frozen = validate_discovery_experiment_spec(spec)
        with self._lock:
            existing = self._results.get(frozen.campaign_id)
            if existing is not None:
                if existing.specification.spec_hash != frozen.spec_hash:
                    raise DiscoveryExperimentIdentityError(
                        "campaign_id is already associated with a different spec_hash"
                    )
                return existing

            result = self._run_new(frozen)
            self._results[frozen.campaign_id] = result
            return result

    def _run_new(self, spec: DiscoveryExperimentSpec) -> DiscoveryResult:
        try:
            snapshot = self._acquire_snapshot(spec)
        except Exception as exc:  # noqa: BLE001 - an external data boundary.
            return DiscoveryResult(
                specification=spec,
                failure=_failure_from_exception(exc, stage="acquisition"),
            )

        snapshot_metadata = _snapshot_metadata(snapshot)
        try:
            benchmark, benchmark_charts = self._run_benchmarks(spec, snapshot)
        except Exception as exc:  # noqa: BLE001 - a deterministic execution boundary.
            return DiscoveryResult(
                specification=spec,
                snapshot=snapshot_metadata,
                failure=_failure_from_exception(exc, stage="execution"),
            )

        candidate_results = tuple(
            self._run_candidate(spec, candidate, snapshot)
            for candidate in spec.candidates
        )
        candidates = tuple(result for result, _ in candidate_results)
        candidate_charts = tuple(
            chart for _, chart in candidate_results if chart is not None
        )
        return add_selection_diagnostics(
            DiscoveryResult(
                specification=spec,
                snapshot=snapshot_metadata,
                benchmark=benchmark,
                candidates=candidates,
                chart_data=(
                    {
                        "candidates": candidate_charts,
                        "benchmarks": benchmark_charts,
                    }
                    if candidate_charts or benchmark_charts
                    else None
                ),
            )
        )

    def _acquire_snapshot(self, spec: DiscoveryExperimentSpec) -> MarketDataSnapshot:
        last_error: Exception | None = None
        symbols = _requested_symbols(spec)
        for _ in range(self._max_acquisition_attempts):
            try:
                snapshot = self._provider.fetch(spec.market_data, symbols)
                _validate_snapshot(spec, snapshot)
            except Exception as exc:  # noqa: BLE001 - an external data boundary.
                last_error = exc
                if not _is_transient_acquisition_error(exc):
                    break
            else:
                return snapshot
        if last_error is None:
            raise RuntimeError("Discovery snapshot acquisition did not run.")
        raise last_error

    def _run_benchmarks(
        self,
        spec: DiscoveryExperimentSpec,
        snapshot: MarketDataSnapshot,
    ) -> tuple[tuple[DiscoveryRunSummary, ...], tuple[DiscoveryBenchmarkChart, ...]]:
        summaries: list[DiscoveryRunSummary] = []
        charts: list[DiscoveryBenchmarkChart] = []
        for benchmark in _benchmarks(spec):
            runs = self._run_with_retries(
                lambda: _execute_benchmark_runs(
                    spec,
                    benchmark,
                    snapshot,
                    self._engine_factory(),
                )
            )
            summaries.extend(_run_summary(run) for run in runs)
            full_window = runs[0]
            charts.append(
                DiscoveryBenchmarkChart(
                    symbol=benchmark,
                    equity_curve=full_window.equity_curve,
                )
            )
        return tuple(summaries), tuple(charts)

    def _run_candidate(
        self,
        spec: DiscoveryExperimentSpec,
        candidate: DiscoveryCandidateSpec,
        snapshot: MarketDataSnapshot,
    ) -> tuple[DiscoveryCandidateResult, DiscoveryCandidateChart | None]:
        try:
            baseline, cost_stress, delay_stress, subperiods = self._run_with_retries(
                lambda: _execute_candidate_runs(
                    spec,
                    candidate,
                    snapshot,
                    self._engine_factory(),
                )
            )
        except Exception as exc:  # noqa: BLE001 - one candidate must not stop others.
            return (
                DiscoveryCandidateResult(
                    candidate_id=candidate.candidate_id,
                    status=DiscoveryCandidateStatus.FAILED,
                    failure=_failure_from_exception(exc, stage="execution"),
                ),
                None,
            )

        baseline_summary = _run_summary(baseline)
        cost_stress_summary = _run_summary(cost_stress)
        delay_stress_summary = _run_summary(delay_stress)
        subperiod_summaries = tuple(_run_summary(run) for run in subperiods)
        return (
            DiscoveryCandidateResult(
                candidate_id=candidate.candidate_id,
                status=DiscoveryCandidateStatus.COMPLETED,
                baseline=baseline_summary,
                cost_stress=cost_stress_summary,
                delay_stress=delay_stress_summary,
                subperiods=subperiod_summaries,
                warnings=_unique_warnings(
                    baseline.warnings,
                    cost_stress.warnings,
                    delay_stress.warnings,
                    *(run.warnings for run in subperiods),
                ),
                eligibility_failures=_eligibility_failures(
                    baseline_summary,
                    cost_stress_summary,
                    subperiod_summaries,
                ),
            ),
            DiscoveryCandidateChart(
                candidate_id=candidate.candidate_id,
                benchmark_symbol=candidate.benchmark,
                equity_curve=baseline.equity_curve,
                drawdown_series=baseline.drawdown_series,
            ),
        )

    def _run_with_retries(self, operation):
        last_error: Exception | None = None
        for _ in range(self._max_attempts):
            try:
                return operation()
            except Exception as exc:  # noqa: BLE001 - engine execution boundary.
                last_error = exc
                if not _is_transient_execution_error(exc):
                    break
        if last_error is None:
            raise RuntimeError("Discovery execution did not run.")
        raise last_error


def run_discovery_experiment(spec: DiscoveryExperimentSpec) -> DiscoveryResult:
    """Run one frozen discovery specification through the default runner."""
    return _DEFAULT_RUNNER.run(spec)


def _validate_snapshot(
    spec: DiscoveryExperimentSpec,
    snapshot: MarketDataSnapshot,
) -> None:
    if snapshot.request != spec.market_data:
        raise DiscoveryMarketDataCoverageError(
            "Market-data provider returned a snapshot for a different frozen request."
        )
    coverage_by_symbol = {
        item.symbol.strip().upper(): item for item in snapshot.coverage
    }
    missing = [
        symbol
        for symbol in _requested_symbols(spec)
        if symbol not in coverage_by_symbol
        or not coverage_by_symbol[symbol].has_test_window_data
    ]
    if missing:
        raise DiscoveryMarketDataCoverageError(
            "No usable discovery-window bars were available for: "
            + ", ".join(missing)
        )


def _execute_benchmark_runs(
    spec: DiscoveryExperimentSpec,
    benchmark: str,
    snapshot: MarketDataSnapshot,
    engine: BacktestEngine,
) -> tuple:
    full_window = engine.run_from_snapshot(
        _backtest_config(
            spec,
            run_id=_benchmark_run_id(spec, benchmark),
            kind=RunKind.BENCHMARK,
            universe=(benchmark,),
            max_positions=1,
            parameters={},
        ),
        _BENCHMARK_STRATEGY_CODE,
        snapshot,
    )
    subperiods = tuple(
        engine.run_from_snapshot(
            _backtest_config(
                spec,
                run_id=_benchmark_run_id(spec, benchmark, subperiod.subperiod_id),
                kind=RunKind.SUBPERIOD,
                universe=(benchmark,),
                max_positions=1,
                market_data=spec.market_data.model_copy(
                    update={
                        "test_start_date": subperiod.start_date,
                        "test_end_date": subperiod.end_date,
                        "date_selection_rationale": subperiod.rationale,
                    }
                ),
                parameters={},
            ),
            _BENCHMARK_STRATEGY_CODE,
            snapshot,
        )
        for subperiod in spec.subperiods
    )
    return (full_window, *subperiods)


def _execute_candidate_runs(
    spec: DiscoveryExperimentSpec,
    candidate: DiscoveryCandidateSpec,
    snapshot: MarketDataSnapshot,
    engine: BacktestEngine,
) -> tuple:
    baseline = engine.run_from_snapshot(
        _backtest_config(
            spec,
            run_id=_candidate_run_id(spec, candidate, "baseline"),
            kind=RunKind.BASELINE,
            candidate=candidate,
        ),
        candidate.strategy_code,
        snapshot,
    )
    cost_stress = engine.run_from_snapshot(
        _backtest_config(
            spec,
            run_id=_candidate_run_id(
                spec, candidate, "cost", spec.cost_stress.variant_id
            ),
            kind=RunKind.COST,
            candidate=candidate,
            transaction_cost_bps=spec.cost_stress.transaction_cost_bps,
        ),
        candidate.strategy_code,
        snapshot,
    )
    delay_stress = engine.run_from_snapshot(
        _backtest_config(
            spec,
            run_id=_candidate_run_id(
                spec, candidate, "delay", spec.delay_stress.variant_id
            ),
            kind=RunKind.DELAY,
            candidate=candidate,
            execution_delay_trading_days=spec.delay_stress.execution_delay_trading_days,
        ),
        candidate.strategy_code,
        snapshot,
    )
    subperiods = tuple(
        engine.run_from_snapshot(
            _backtest_config(
                spec,
                run_id=_candidate_run_id(
                    spec, candidate, "subperiod", subperiod.subperiod_id
                ),
                kind=RunKind.SUBPERIOD,
                candidate=candidate,
                market_data=spec.market_data.model_copy(
                    update={
                        "test_start_date": subperiod.start_date,
                        "test_end_date": subperiod.end_date,
                        "date_selection_rationale": subperiod.rationale,
                    }
                ),
            ),
            candidate.strategy_code,
            snapshot,
        )
        for subperiod in spec.subperiods
    )
    return baseline, cost_stress, delay_stress, subperiods


def _backtest_config(
    spec: DiscoveryExperimentSpec,
    *,
    run_id: str,
    kind: RunKind,
    candidate: DiscoveryCandidateSpec | None = None,
    universe: tuple[str, ...] | None = None,
    max_positions: int | None = None,
    market_data=None,
    parameters: dict[str, str | bool | int | float] | None = None,
    transaction_cost_bps: float | None = None,
    execution_delay_trading_days: int = 0,
) -> FrozenBacktestConfig:
    if candidate is None and universe is None:
        raise ValueError("candidate or benchmark universe is required")
    if candidate is None:
        if max_positions is None or parameters is None:
            raise ValueError("benchmark runs require positions and parameters")
        active_universe = universe
        active_max_positions = max_positions
        active_parameters = parameters
    else:
        active_universe = universe or candidate.universe
        active_max_positions = max_positions or candidate.max_positions
        active_parameters = (
            parameters
            if parameters is not None
            else _scalar_values(candidate.parameters)
        )
    return FrozenBacktestConfig(
        run_id=run_id,
        run_kind=kind,
        universe=active_universe,
        market_data=market_data or spec.market_data,
        initial_capital=spec.portfolio.initial_capital,
        position_sizing=spec.portfolio.position_sizing,
        max_positions=active_max_positions,
        fill_timing=spec.portfolio.fill_timing,
        transaction_cost_bps=(
            spec.portfolio.transaction_cost_bps
            if transaction_cost_bps is None
            else transaction_cost_bps
        ),
        allow_short=spec.portfolio.allow_short,
        execution_delay_trading_days=execution_delay_trading_days,
        strategy_parameters=active_parameters,
        engine_version=spec.engine_version,
    )


def _eligibility_failures(
    baseline: DiscoveryRunSummary,
    cost_stress: DiscoveryRunSummary,
    subperiods: Sequence[DiscoveryRunSummary],
) -> tuple[str, ...]:
    """Apply the fixed per-configuration discovery eligibility gates."""
    failures: list[str] = []
    trade_count = baseline.metrics.num_trades
    if trade_count < 20:
        failures.append(
            "baseline completed trade count must be at least 20 "
            f"(observed {trade_count})"
        )
    cost_return = cost_stress.metrics.total_return_pct
    if cost_return <= 0:
        failures.append(
            "20 bps cost-stress total return must remain positive "
            f"(observed {cost_return:g}%)"
        )
    positive_subperiods = sum(
        item.metrics.sharpe_ratio > 0 for item in subperiods
    )
    if positive_subperiods < 3:
        failures.append(
            "at least three of four subperiod Sharpe ratios must be positive "
            f"(observed {positive_subperiods})"
        )
    return tuple(failures)


def _requested_symbols(spec: DiscoveryExperimentSpec) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            symbol.strip().upper()
            for candidate in spec.candidates
            for symbol in (*candidate.universe, candidate.benchmark)
        )
    )


def _benchmarks(spec: DiscoveryExperimentSpec) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            candidate.benchmark.strip().upper() for candidate in spec.candidates
        )
    )


def _candidate_run_id(
    spec: DiscoveryExperimentSpec,
    candidate: DiscoveryCandidateSpec,
    run_type: str,
    variant_id: str | None = None,
) -> str:
    return ":".join(
        value
        for value in (spec.campaign_id, candidate.candidate_id, run_type, variant_id)
        if value is not None
    )


def _benchmark_run_id(
    spec: DiscoveryExperimentSpec,
    benchmark: str,
    subperiod_id: str | None = None,
) -> str:
    return ":".join(
        value
        for value in (spec.campaign_id, "benchmark", benchmark, subperiod_id)
        if value is not None
    )


def _run_summary(result) -> DiscoveryRunSummary:
    return DiscoveryRunSummary(
        run_id=result.run_id,
        metrics=result.metrics,
        warnings=result.warnings,
    )


def _snapshot_metadata(snapshot: MarketDataSnapshot) -> MarketDataSnapshotMetadata:
    return MarketDataSnapshotMetadata(
        request=snapshot.request,
        provider=snapshot.provider,
        provider_library_version=snapshot.provider_library_version,
        fetched_at=snapshot.fetched_at,
        data_hash=snapshot.data_hash,
        coverage=snapshot.coverage,
        warnings=snapshot.warnings,
    )


def _scalar_values(parameters) -> dict[str, str | bool | int | float]:
    return {name: parameter.value for name, parameter in parameters.items()}


def _unique_warnings(*warning_groups: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(warning for group in warning_groups for warning in group)
    )


def _is_transient_execution_error(error: Exception) -> bool:
    return isinstance(
        error, ConnectionError | OSError | TimeoutError
    ) and not isinstance(error, MarketDataAcquisitionError | StrategyExecutionError)


def _is_transient_acquisition_error(error: Exception) -> bool:
    return isinstance(
        error,
        ConnectionError | OSError | TimeoutError | TransientMarketDataAcquisitionError,
    ) and not isinstance(error, DiscoveryMarketDataCoverageError)


def _failure_from_exception(
    error: Exception,
    *,
    stage: str,
) -> ExperimentFailure:
    return ExperimentFailure(
        stage=stage,
        error_type=type(error).__name__,
        message=str(error) or "Discovery experiment did not complete.",
    )


_DEFAULT_RUNNER = DiscoveryExperimentRunner()
