"""Deterministic execution of one frozen validation experiment.

This module is intentionally independent of agents, prompts, and reports.  It
owns the narrow boundary from a deterministically built :class:`ExperimentSpec` to
typed, immutable core evidence.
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
from agent_runtime.workflow.validation.models import (
    CompletedRuns,
    CompletedVariantRun,
    AnalysisParameter,
    CostVariantSpec,
    DelayVariantSpec,
    ExecutionAssumptionResult,
    ExperimentAttempt,
    ExperimentFailure,
    ExperimentSpec,
    ExperimentSummary,
    LiquidityVariantSpec,
    MarketDataSnapshotMetadata,
    ParameterVariantSpec,
    PerformanceEvidence,
    PerformanceMetrics,
    ReturnComparisonPoint,
    RiskEvidence,
    RiskMetrics,
    RobustnessEvidence,
    SubperiodResult,
    SubperiodSpec,
    ValidationEvidence,
    ValidationExperimentResult,
    VariantResult,
)

MAX_EXECUTION_ATTEMPTS = 3

_BENCHMARK_STRATEGY_CODE = """\
def generate_signals(data, parameters):
    signals = pd.Series(["HOLD"] * len(data), index=data.index)
    entry_date = pd.Timestamp(parameters["benchmark_entry_date"]).date()
    matching = data.index[data["date"].eq(entry_date)]
    if len(matching):
        signals.loc[matching[0]] = "BUY"
    return signals
"""

_KNOWN_LIMITATIONS = (
    "Daily OHLCV proxies cannot reproduce intraday quotes, order-book depth, queue position, partial fills, or multi-day execution.",
    "Orders above 10% of lagged ADV are outside the supported model.",
    "Short selling is disabled, so borrow availability and costs are not applicable.",
)


class ExperimentSpecValidationError(ValueError):
    """A submitted spec is incompatible with the current engine."""


class ExperimentIdentityError(ValueError):
    """One experiment ID was reused with a different frozen specification."""


class MarketDataCoverageError(ValueError):
    """The acquired snapshot lacks a required strategy or benchmark series."""


def validate_experiment_spec(spec: ExperimentSpec) -> ExperimentSpec:
    """Revalidate canonical fields and reject unsupported execution choices.

    Pydantic validates an ``ExperimentSpec`` when it is constructed.  Replaying
    that validation at the execution boundary protects callers that built a
    model with ``model_construct`` and makes this function the explicit
    specification-to-runner gate.
    """
    try:
        frozen = ExperimentSpec.model_validate(spec.model_dump())
    except (AttributeError, ValidationError) as exc:
        raise ExperimentSpecValidationError(
            f"Invalid frozen experiment specification: {exc}"
        ) from exc
    if frozen.engine_version != ENGINE_VERSION:
        raise ExperimentSpecValidationError(
            "ExperimentSpec engine_version is unsupported by this runner: "
            f"{frozen.engine_version!r}; expected {ENGINE_VERSION!r}."
        )
    return frozen


class ValidationExperimentRunner:
    """Job-local runner with idempotency for ``(experiment_id, spec_hash)``.

    Each runner owns its completed-result cache.  Phase 5 will bind one runner
    to one validation workflow job; a module-level instance below is provided
    only for the custom-tool-shaped function used before workflow routing.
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
        self._results: dict[str, ValidationExperimentResult] = {}
        self._lock = RLock()

    def run(self, spec: ExperimentSpec) -> ValidationExperimentResult:
        """Execute a frozen spec once, returning the cached result on repeats."""
        frozen = validate_experiment_spec(spec)
        with self._lock:
            existing = self._results.get(frozen.experiment_id)
            if existing is not None:
                if existing.spec_hash != frozen.spec_hash:
                    raise ExperimentIdentityError(
                        "experiment_id is already associated with a different spec_hash"
                    )
                return existing

            result = self._run_new(frozen)
            self._results[frozen.experiment_id] = result
            return result

    def _run_new(self, spec: ExperimentSpec) -> ValidationExperimentResult:
        attempts: list[ExperimentAttempt] = []
        snapshot = self._acquire_snapshot(spec, attempts)
        if snapshot is None:
            failure = _failure_from_attempts(attempts, stage="acquisition")
            return _insufficient_result(spec, attempts, failure)

        snapshot_metadata = _snapshot_metadata(snapshot)
        for attempt_number in range(1, self._max_attempts + 1):
            try:
                completed_runs = _execute_completed_runs(
                    spec, snapshot, self._engine_factory()
                )
                evidence = _build_core_evidence(spec, snapshot, completed_runs)
            except Exception as exc:  # noqa: BLE001 - an execution boundary.
                attempts.append(
                    ExperimentAttempt(
                        phase="execution",
                        attempt_number=attempt_number,
                        status="failed",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
                if not _is_transient_execution_error(exc):
                    break
            else:
                attempts.append(
                    ExperimentAttempt(
                        phase="execution",
                        attempt_number=attempt_number,
                        status="succeeded",
                    )
                )
                warnings = _unique_warnings(
                    snapshot.warnings,
                    *(run.warnings for run in _all_runs(completed_runs)),
                )
                return ValidationExperimentResult(
                    experiment_id=spec.experiment_id,
                    hypothesis_id=spec.hypothesis_id,
                    frozen_spec=spec,
                    spec_hash=spec.spec_hash or "",
                    status="completed",
                    data_snapshot=snapshot_metadata,
                    completed_runs=completed_runs,
                    evidence=evidence,
                    warnings=warnings,
                    attempt_history=tuple(attempts),
                )

        failure = _failure_from_attempts(attempts, stage="execution")
        return _insufficient_result(
            spec,
            attempts,
            failure,
            data_snapshot=snapshot_metadata,
            warnings=snapshot.warnings,
        )

    def _acquire_snapshot(
        self, spec: ExperimentSpec, attempts: list[ExperimentAttempt]
    ) -> MarketDataSnapshot | None:
        symbols = _requested_symbols(spec)
        for attempt_number in range(1, self._max_acquisition_attempts + 1):
            try:
                snapshot = self._provider.fetch(spec.market_data, symbols)
                _validate_snapshot(spec, snapshot)
            except Exception as exc:  # noqa: BLE001 - an external data boundary.
                attempts.append(
                    ExperimentAttempt(
                        phase="acquisition",
                        attempt_number=attempt_number,
                        status="failed",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )
                if not _is_transient_acquisition_error(exc):
                    break
            else:
                attempts.append(
                    ExperimentAttempt(
                        phase="acquisition",
                        attempt_number=attempt_number,
                        status="succeeded",
                    )
                )
                return snapshot
        return None


def run_validation_experiment(spec: ExperimentSpec) -> ValidationExperimentResult:
    """Run one frozen validation experiment through the default runner."""
    return _DEFAULT_RUNNER.run(spec)


def _validate_snapshot(spec: ExperimentSpec, snapshot: MarketDataSnapshot) -> None:
    if snapshot.request != spec.market_data:
        raise MarketDataCoverageError(
            "Market-data provider returned a snapshot for a different frozen request."
        )
    coverage_by_symbol = {item.symbol: item for item in snapshot.coverage}
    missing = [
        symbol
        for symbol in _requested_symbols(spec)
        if symbol not in coverage_by_symbol
        or not coverage_by_symbol[symbol].has_test_window_data
    ]
    if missing:
        raise MarketDataCoverageError(
            "No usable test-window bars were available for: " + ", ".join(missing)
        )


def _execute_completed_runs(
    spec: ExperimentSpec,
    snapshot: MarketDataSnapshot,
    engine: BacktestEngine,
) -> CompletedRuns:
    baseline = engine.run_from_snapshot(
        _backtest_config(spec, run_id=_run_id(spec, "baseline"), kind=RunKind.BASELINE),
        spec.strategy_code,
        snapshot,
    )
    benchmark = engine.run_from_snapshot(
        _backtest_config(
            spec,
            run_id=_run_id(spec, "benchmark"),
            kind=RunKind.BENCHMARK,
            universe=(spec.benchmark,),
            max_positions=1,
            parameters={
                "benchmark_entry_date": spec.market_data.test_start_date.isoformat()
            },
        ),
        _BENCHMARK_STRATEGY_CODE,
        snapshot,
    )
    parameter_variants = tuple(
        CompletedVariantRun(
            variant_id=variant.variant_id,
            result=engine.run_from_snapshot(
                _backtest_config(
                    spec,
                    run_id=_run_id(spec, "parameter", variant.variant_id),
                    kind=RunKind.PARAMETER,
                    parameters=_merge_parameters(spec, variant),
                ),
                spec.strategy_code,
                snapshot,
            ),
        )
        for variant in spec.parameter_variants
    )
    cost_variants = tuple(
        CompletedVariantRun(
            variant_id=variant.variant_id,
            result=engine.run_from_snapshot(
                _backtest_config(
                    spec,
                    run_id=_run_id(spec, "cost", variant.variant_id),
                    kind=RunKind.COST,
                    transaction_cost_bps=variant.transaction_cost_bps,
                ),
                spec.strategy_code,
                snapshot,
            ),
        )
        for variant in spec.transaction_cost_variants
    )
    delay_variants = tuple(
        CompletedVariantRun(
            variant_id=variant.variant_id,
            result=engine.run_from_snapshot(
                _backtest_config(
                    spec,
                    run_id=_run_id(spec, "delay", variant.variant_id),
                    kind=RunKind.DELAY,
                    execution_delay_trading_days=variant.execution_delay_trading_days,
                ),
                spec.strategy_code,
                snapshot,
            ),
        )
        for variant in spec.execution_delay_variants
    )
    liquidity_variants = tuple(
        CompletedVariantRun(
            variant_id=variant.variant_id,
            result=engine.run_from_snapshot(
                _backtest_config(
                    spec,
                    run_id=_run_id(spec, "liquidity", variant.variant_id),
                    kind=RunKind.LIQUIDITY,
                    liquidity_model=variant.liquidity_model,
                ),
                spec.strategy_code,
                snapshot,
            ),
        )
        for variant in spec.liquidity_variants
    )
    subperiods = tuple(
        CompletedVariantRun(
            variant_id=subperiod.subperiod_id,
            result=engine.run_from_snapshot(
                _backtest_config(
                    spec,
                    run_id=_run_id(spec, "subperiod", subperiod.subperiod_id),
                    kind=RunKind.SUBPERIOD,
                    market_data=spec.market_data.model_copy(
                        update={
                            "test_start_date": subperiod.start_date,
                            "test_end_date": subperiod.end_date,
                            "date_selection_rationale": subperiod.rationale,
                        }
                    ),
                ),
                spec.strategy_code,
                snapshot,
            ),
        )
        for subperiod in spec.subperiods
    )
    return CompletedRuns(
        baseline=baseline,
        benchmark=benchmark,
        parameter_variants=parameter_variants,
        transaction_cost_variants=cost_variants,
        execution_delay_variants=delay_variants,
        liquidity_variants=liquidity_variants,
        subperiods=subperiods,
    )


def _backtest_config(
    spec: ExperimentSpec,
    *,
    run_id: str,
    kind: RunKind,
    universe: tuple[str, ...] | None = None,
    max_positions: int | None = None,
    market_data=None,
    parameters: dict[str, str | bool | int | float] | None = None,
    transaction_cost_bps: float | None = None,
    liquidity_model=None,
    execution_delay_trading_days: int = 0,
) -> FrozenBacktestConfig:
    """Translate immutable specification fields into one engine config."""
    return FrozenBacktestConfig(
        run_id=run_id,
        run_kind=kind,
        universe=universe or spec.universe,
        market_data=market_data or spec.market_data,
        initial_capital=spec.portfolio.initial_capital,
        position_sizing=spec.portfolio.position_sizing,
        max_positions=max_positions or spec.portfolio.max_positions,
        fill_timing=spec.portfolio.fill_timing,
        transaction_cost_bps=(
            spec.portfolio.transaction_cost_bps
            if transaction_cost_bps is None
            else transaction_cost_bps
        ),
        liquidity_model=(
            spec.portfolio.liquidity_model
            if liquidity_model is None
            else liquidity_model
        ),
        allow_short=spec.portfolio.allow_short,
        execution_delay_trading_days=execution_delay_trading_days,
        strategy_parameters=parameters or _scalar_values(spec.baseline_parameters),
        engine_version=spec.engine_version,
    )


def _build_core_evidence(
    spec: ExperimentSpec,
    snapshot: MarketDataSnapshot,
    completed_runs: CompletedRuns,
) -> ValidationEvidence:
    baseline = completed_runs.baseline
    benchmark = completed_runs.benchmark
    baseline_metrics = baseline.metrics
    benchmark_metrics = benchmark.metrics
    warnings = _unique_warnings(
        snapshot.warnings,
        *(run.warnings for run in _all_runs(completed_runs)),
    )
    return ValidationEvidence(
        experiment=ExperimentSummary(
            experiment_id=spec.experiment_id,
            hypothesis_id=spec.hypothesis_id,
            spec_hash=spec.spec_hash or "",
            universe=spec.universe,
            benchmark=spec.benchmark,
            test_start_date=spec.market_data.test_start_date,
            test_end_date=spec.market_data.test_end_date,
            data_hash=snapshot.data_hash,
            baseline_run_id=baseline.run_id,
            benchmark_run_id=benchmark.run_id,
            warnings=warnings,
            limitations=_KNOWN_LIMITATIONS,
        ),
        performance=PerformanceEvidence(
            metrics=PerformanceMetrics(
                total_return_pct=baseline_metrics.total_return_pct,
                benchmark_return_pct=benchmark_metrics.total_return_pct,
                excess_return_pct=round(
                    baseline_metrics.total_return_pct
                    - benchmark_metrics.total_return_pct,
                    8,
                ),
                cagr_pct=baseline_metrics.cagr_pct,
                sharpe_ratio=baseline_metrics.sharpe_ratio,
                win_rate_pct=baseline_metrics.win_rate_pct,
                profit_factor=baseline_metrics.profit_factor,
                number_of_trades=baseline_metrics.num_trades,
            ),
            cumulative_returns=_return_comparison(baseline, benchmark),
        ),
        risk=RiskEvidence(
            metrics=RiskMetrics(
                annualized_volatility_pct=baseline_metrics.annualized_volatility_pct,
                max_drawdown_pct=baseline_metrics.max_drawdown_pct,
                sortino_ratio=baseline_metrics.sortino_ratio,
                downside_deviation_pct=baseline_metrics.downside_deviation_pct,
                worst_day_return_pct=baseline_metrics.worst_day_return_pct,
            ),
            drawdown_series=baseline.drawdown_series,
        ),
        robustness=RobustnessEvidence(
            variants=tuple(
                VariantResult(
                    variant_id=item.variant_id,
                    run_id=item.result.run_id,
                    metrics=item.result.metrics,
                )
                for item in completed_runs.parameter_variants
            ),
            subperiods=tuple(
                _subperiod_evidence(item, spec.subperiods)
                for item in completed_runs.subperiods
            ),
            baseline_liquidity_model=spec.portfolio.liquidity_model,
            execution_assumptions=(
                tuple(
                    _cost_evidence(item, spec.transaction_cost_variants)
                    for item in completed_runs.transaction_cost_variants
                )
                + tuple(
                    _delay_evidence(item, spec.execution_delay_variants)
                    for item in completed_runs.execution_delay_variants
                )
                + tuple(
                    _liquidity_evidence(item, spec.liquidity_variants)
                    for item in completed_runs.liquidity_variants
                )
            ),
        ),
    )


def _return_comparison(baseline, benchmark) -> tuple[ReturnComparisonPoint, ...]:
    baseline_values = {point.date: point.value for point in baseline.equity_curve}
    benchmark_values = {point.date: point.value for point in benchmark.equity_curve}
    shared_dates = sorted(set(baseline_values) & set(benchmark_values))
    if not shared_dates:
        raise ValueError("Baseline and benchmark equity curves have no shared dates.")
    return tuple(
        ReturnComparisonPoint(
            date=day,
            strategy_cumulative_return_pct=round(
                (baseline_values[day] / baseline.config.initial_capital - 1) * 100,
                8,
            ),
            benchmark_cumulative_return_pct=round(
                (benchmark_values[day] / benchmark.config.initial_capital - 1) * 100,
                8,
            ),
        )
        for day in shared_dates
    )


def _subperiod_evidence(
    item: CompletedVariantRun, specs: Sequence[SubperiodSpec]
) -> SubperiodResult:
    matching = next(spec for spec in specs if spec.subperiod_id == item.variant_id)
    return SubperiodResult(
        subperiod_id=item.variant_id,
        run_id=item.result.run_id,
        start_date=matching.start_date,
        end_date=matching.end_date,
        metrics=item.result.metrics,
    )


def _cost_evidence(
    item: CompletedVariantRun, specs: Sequence[CostVariantSpec]
) -> ExecutionAssumptionResult:
    matching = next(spec for spec in specs if spec.variant_id == item.variant_id)
    return ExecutionAssumptionResult(
        variant_id=item.variant_id,
        run_id=item.result.run_id,
        assumption="transaction_cost_bps",
        value=matching.transaction_cost_bps,
        metrics=item.result.metrics,
    )


def _delay_evidence(
    item: CompletedVariantRun, specs: Sequence[DelayVariantSpec]
) -> ExecutionAssumptionResult:
    matching = next(spec for spec in specs if spec.variant_id == item.variant_id)
    return ExecutionAssumptionResult(
        variant_id=item.variant_id,
        run_id=item.result.run_id,
        assumption="execution_delay_trading_days",
        value=matching.execution_delay_trading_days,
        metrics=item.result.metrics,
    )


def _liquidity_evidence(
    item: CompletedVariantRun, specs: Sequence[LiquidityVariantSpec]
) -> ExecutionAssumptionResult:
    matching = next(spec for spec in specs if spec.variant_id == item.variant_id)
    model = matching.liquidity_model
    return ExecutionAssumptionResult(
        variant_id=item.variant_id,
        run_id=item.result.run_id,
        assumption="daily_ohlcv_liquidity",
        value=model.impact_coefficient,
        parameters=(
            AnalysisParameter(name="model", value=model.model),
            AnalysisParameter(
                name="lookback_trading_days", value=model.lookback_trading_days
            ),
            AnalysisParameter(name="spread_multiplier", value=model.spread_multiplier),
            AnalysisParameter(name="impact_coefficient", value=model.impact_coefficient),
            AnalysisParameter(
                name="max_participation_rate", value=model.max_participation_rate
            ),
        ),
        metrics=item.result.metrics,
    )


def _requested_symbols(spec: ExperimentSpec) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*spec.universe, spec.benchmark)))


def _scalar_values(parameters) -> dict[str, str | bool | int | float]:
    return {name: parameter.value for name, parameter in parameters.items()}


def _merge_parameters(
    spec: ExperimentSpec, variant: ParameterVariantSpec
) -> dict[str, str | bool | int | float]:
    merged = _scalar_values(spec.baseline_parameters)
    merged.update(_scalar_values(variant.parameters))
    return merged


def _run_id(spec: ExperimentSpec, run_type: str, variant_id: str | None = None) -> str:
    return ":".join(
        value
        for value in (spec.experiment_id, run_type, variant_id)
        if value is not None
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


def _all_runs(completed_runs: CompletedRuns):
    yield completed_runs.baseline
    yield completed_runs.benchmark
    for group in (
        completed_runs.parameter_variants,
        completed_runs.transaction_cost_variants,
        completed_runs.execution_delay_variants,
        completed_runs.liquidity_variants,
        completed_runs.subperiods,
    ):
        yield from (item.result for item in group)


def _unique_warnings(*warning_groups: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(warning for group in warning_groups for warning in group)
    )


def _is_transient_execution_error(error: Exception) -> bool:
    return isinstance(
        error, ConnectionError | OSError | TimeoutError
    ) and not isinstance(error, MarketDataAcquisitionError | StrategyExecutionError)


def _is_transient_acquisition_error(error: Exception) -> bool:
    """Retry only provider-transport failures; data defects are deterministic."""
    return isinstance(
        error,
        ConnectionError | OSError | TimeoutError | TransientMarketDataAcquisitionError,
    ) and not isinstance(error, MarketDataCoverageError)


def _failure_from_attempts(
    attempts: Sequence[ExperimentAttempt], *, stage: str
) -> ExperimentFailure:
    failures = [
        attempt
        for attempt in attempts
        if attempt.phase == stage and attempt.status == "failed"
    ]
    latest = failures[-1]
    return ExperimentFailure(
        stage=stage,
        error_type=latest.error_type or "ExperimentError",
        message=latest.message or "Experiment did not complete.",
    )


def _insufficient_result(
    spec: ExperimentSpec,
    attempts: Sequence[ExperimentAttempt],
    failure: ExperimentFailure,
    *,
    data_snapshot: MarketDataSnapshotMetadata | None = None,
    warnings: Sequence[str] = (),
) -> ValidationExperimentResult:
    return ValidationExperimentResult(
        experiment_id=spec.experiment_id,
        hypothesis_id=spec.hypothesis_id,
        frozen_spec=spec,
        spec_hash=spec.spec_hash or "",
        status="insufficient_evidence",
        data_snapshot=data_snapshot,
        warnings=tuple(warnings),
        attempt_history=tuple(attempts),
        failure=failure,
    )


_DEFAULT_RUNNER = ValidationExperimentRunner()
