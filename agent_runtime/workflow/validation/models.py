"""Immutable, JSON-safe validation planning and core-evidence contracts.

These models define the frozen boundary between a selected research hypothesis,
the deterministic experiment runner, and later investigator/report phases.
They contain no agent, prompt, or report-rendering logic.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_runtime.backtest.contracts import MarketDataRequest
from agent_runtime.backtest.data import SymbolCoverage
from agent_runtime.backtest.models import (
    BacktestMetrics,
    BacktestResult,
    DrawdownPoint,
    RunKind,
)

_SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,14}$")


class FrozenValidationModel(BaseModel):
    """Base model for verdict-affecting validation contracts."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ScalarParameter(FrozenValidationModel):
    """One explicit scalar strategy parameter and its meaning."""

    value: str | bool | int | float
    description: str = Field(min_length=1)
    unit: str | None = None

    @field_validator("value")
    @classmethod
    def value_must_be_finite(cls, value: str | bool | int | float):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("scalar parameter values must be finite")
        if isinstance(value, str) and not value.strip():
            raise ValueError("string scalar parameter values must be non-empty")
        return value


class FrozenHypothesis(FrozenValidationModel):
    """The complete, read-only handoff received by the Validation Team."""

    hypothesis_id: str = Field(min_length=1)
    hypothesis_version: int = Field(ge=1)
    thesis: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    universe: tuple[str, ...] = Field(min_length=1)
    signal_description: str = Field(min_length=1)
    entry_rule: str = Field(min_length=1)
    exit_rule: str = Field(min_length=1)
    holding_period: str | None = None
    parameters: dict[str, ScalarParameter] = Field(min_length=1)
    benchmark: str = Field(min_length=1)
    supporting_evidence: tuple[str, ...] = Field(min_length=1)

    @field_validator("universe")
    @classmethod
    def universe_must_contain_unique_symbols(
        cls, symbols: tuple[str, ...]
    ) -> tuple[str, ...]:
        _validate_symbols(symbols, field_name="universe")
        return symbols

    @field_validator("benchmark")
    @classmethod
    def benchmark_must_be_a_symbol(cls, symbol: str) -> str:
        _validate_symbols((symbol,), field_name="benchmark")
        return symbol

    @field_validator("parameters")
    @classmethod
    def parameter_names_must_be_nonempty(
        cls, parameters: dict[str, ScalarParameter]
    ) -> dict[str, ScalarParameter]:
        if any(not name.strip() for name in parameters):
            raise ValueError("parameter names must be non-empty")
        return parameters


class ParameterVariantSpec(FrozenValidationModel):
    """A preregistered variation of one or more baseline parameters."""

    variant_id: str = Field(min_length=1)
    parameters: dict[str, ScalarParameter] = Field(min_length=1)
    rationale: str = Field(min_length=1)


class CostVariantSpec(FrozenValidationModel):
    """A preregistered rerun at a different transaction-cost assumption."""

    variant_id: str = Field(min_length=1)
    transaction_cost_bps: float = Field(ge=0, le=10_000)
    rationale: str = Field(min_length=1)


class DelayVariantSpec(FrozenValidationModel):
    """A preregistered rerun with delayed signal execution."""

    variant_id: str = Field(min_length=1)
    execution_delay_trading_days: int = Field(gt=0, le=20)
    rationale: str = Field(min_length=1)


class SubperiodSpec(FrozenValidationModel):
    """A preregistered in-sample slice for time-stability evaluation."""

    subperiod_id: str = Field(min_length=1)
    start_date: date
    end_date: date
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def dates_must_be_ordered(self) -> SubperiodSpec:
        if self.end_date <= self.start_date:
            raise ValueError("subperiod end_date must be after start_date")
        return self


class PortfolioSpec(FrozenValidationModel):
    """The portfolio and execution assumptions used by every planned run."""

    initial_capital: float = Field(gt=0)
    position_sizing: Literal["equal_weight", "inverse_volatility"]
    max_positions: int = Field(gt=0)
    fill_timing: Literal["next_day_open"]
    transaction_cost_bps: float = Field(ge=0, le=10_000)
    allow_short: bool = False


class ExperimentSpec(FrozenValidationModel):
    """A complete, canonical, preregistered validation experiment."""

    experiment_id: str = Field(min_length=1)
    hypothesis_id: str = Field(min_length=1)
    hypothesis_version: int = Field(ge=1)
    universe: tuple[str, ...] = Field(min_length=1)
    benchmark: str = Field(min_length=1)
    market_data: MarketDataRequest
    strategy_code: str = Field(min_length=1)
    strategy_code_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    baseline_parameters: dict[str, ScalarParameter] = Field(min_length=1)
    parameter_variants: tuple[ParameterVariantSpec, ...] = ()
    transaction_cost_variants: tuple[CostVariantSpec, ...] = ()
    execution_delay_variants: tuple[DelayVariantSpec, ...] = ()
    subperiods: tuple[SubperiodSpec, ...] = ()
    portfolio: PortfolioSpec
    engine_version: str = Field(min_length=1)
    spec_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @field_validator("universe")
    @classmethod
    def spec_universe_must_contain_unique_symbols(
        cls, symbols: tuple[str, ...]
    ) -> tuple[str, ...]:
        _validate_symbols(symbols, field_name="universe")
        return symbols

    @field_validator("benchmark")
    @classmethod
    def spec_benchmark_must_be_a_symbol(cls, symbol: str) -> str:
        _validate_symbols((symbol,), field_name="benchmark")
        return symbol

    @model_validator(mode="after")
    def validate_and_freeze_hash(self) -> ExperimentSpec:
        if self.strategy_code_hash != strategy_code_digest(self.strategy_code):
            raise ValueError("strategy_code_hash does not match strategy_code")
        if self.portfolio.max_positions > len(self.universe):
            raise ValueError("portfolio.max_positions cannot exceed universe size")

        baseline_names = set(self.baseline_parameters)
        for variant in self.parameter_variants:
            unknown = set(variant.parameters) - baseline_names
            if unknown:
                raise ValueError(
                    "parameter variant contains unknown baseline parameter(s): "
                    + ", ".join(sorted(unknown))
                )
            if all(
                variant.parameters[name] == self.baseline_parameters[name]
                for name in variant.parameters
            ):
                raise ValueError("parameter variant must change a baseline parameter")

        _validate_unique_ids(self.parameter_variants, "variant_id", "parameter variant")
        _validate_unique_ids(
            self.transaction_cost_variants, "variant_id", "cost variant"
        )
        _validate_unique_ids(
            self.execution_delay_variants, "variant_id", "delay variant"
        )
        _validate_unique_ids(self.subperiods, "subperiod_id", "subperiod")

        for subperiod in self.subperiods:
            if (
                subperiod.start_date < self.market_data.test_start_date
                or subperiod.end_date > self.market_data.test_end_date
            ):
                raise ValueError("subperiod must be contained in the test window")

        expected_hash = self.canonical_hash()
        if self.spec_hash is not None and self.spec_hash != expected_hash:
            raise ValueError("spec_hash does not match the canonical specification")
        object.__setattr__(self, "spec_hash", expected_hash)
        return self

    def canonical_payload(self) -> dict:
        """Return the exact JSON-compatible payload used to identify this spec."""
        return self.model_dump(mode="json", exclude={"spec_hash"})

    def canonical_json(self) -> str:
        """Serialize the verdict-affecting fields in one stable representation."""
        return json.dumps(
            self.canonical_payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    def canonical_hash(self) -> str:
        """Return the SHA-256 hash of the canonical experiment payload."""
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class MarketDataSnapshotMetadata(FrozenValidationModel):
    """Serializable provenance for the job-local bar snapshot.

    The normalized bars remain in workflow memory.  Retaining metadata here
    documents exactly what was acquired without copying the full raw dataset
    into every validation result.
    """

    request: MarketDataRequest
    provider: str = Field(min_length=1)
    provider_library_version: str = Field(min_length=1)
    fetched_at: datetime
    data_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    coverage: tuple[SymbolCoverage, ...]
    warnings: tuple[str, ...] = ()


class ExperimentSummary(FrozenValidationModel):
    """Shared experiment context required by every future investigator."""

    experiment_id: str = Field(min_length=1)
    hypothesis_id: str = Field(min_length=1)
    spec_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    universe: tuple[str, ...] = Field(min_length=1)
    benchmark: str = Field(min_length=1)
    test_start_date: date
    test_end_date: date
    data_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    baseline_run_id: str = Field(min_length=1)
    benchmark_run_id: str = Field(min_length=1)
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


class PerformanceMetrics(FrozenValidationModel):
    """Mandatory performance metrics with percentages explicitly named."""

    total_return_pct: float
    benchmark_return_pct: float
    excess_return_pct: float
    cagr_pct: float
    sharpe_ratio: float
    win_rate_pct: float = Field(ge=0, le=100)
    profit_factor: float | Literal["infinity"]
    number_of_trades: int = Field(ge=0)


class ReturnComparisonPoint(FrozenValidationModel):
    """Cumulative strategy and benchmark returns for one common trading date."""

    date: date
    strategy_cumulative_return_pct: float
    benchmark_cumulative_return_pct: float


class PerformanceEvidence(FrozenValidationModel):
    """Core performance evidence; derived analyses are added in Phase 3."""

    metrics: PerformanceMetrics
    cumulative_returns: tuple[ReturnComparisonPoint, ...]


class RiskMetrics(FrozenValidationModel):
    """Mandatory downside and variability measures for the baseline run."""

    annualized_volatility_pct: float = Field(ge=0)
    max_drawdown_pct: float = Field(le=0)
    sortino_ratio: float
    downside_deviation_pct: float = Field(ge=0)
    worst_day_return_pct: float


class RiskEvidence(FrozenValidationModel):
    """Core risk evidence; derived analyses are added in Phase 3."""

    metrics: RiskMetrics
    drawdown_series: tuple[DrawdownPoint, ...]


class VariantResult(FrozenValidationModel):
    """Metrics from one preregistered parameter sensitivity rerun."""

    variant_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    metrics: BacktestMetrics


class SubperiodResult(FrozenValidationModel):
    """Metrics from one preregistered time-stability rerun."""

    subperiod_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    start_date: date
    end_date: date
    metrics: BacktestMetrics

    @model_validator(mode="after")
    def dates_must_be_ordered(self) -> SubperiodResult:
        if self.end_date <= self.start_date:
            raise ValueError("subperiod end_date must be after start_date")
        return self


class ExecutionAssumptionResult(FrozenValidationModel):
    """Metrics from a frozen transaction-cost or execution-delay rerun."""

    variant_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    assumption: Literal["transaction_cost_bps", "execution_delay_trading_days"]
    value: float | int
    metrics: BacktestMetrics


class RobustnessEvidence(FrozenValidationModel):
    """Mandatory preregistered sensitivity and subperiod outcomes."""

    variants: tuple[VariantResult, ...] = ()
    subperiods: tuple[SubperiodResult, ...] = ()
    execution_assumptions: tuple[ExecutionAssumptionResult, ...] = ()


class ValidationEvidence(FrozenValidationModel):
    """The immutable core evidence generated before investigators begin."""

    experiment: ExperimentSummary
    performance: PerformanceEvidence
    risk: RiskEvidence
    robustness: RobustnessEvidence


class CompletedVariantRun(FrozenValidationModel):
    """A named completed engine result retained for later deterministic work."""

    variant_id: str = Field(min_length=1)
    result: BacktestResult


class CompletedRuns(FrozenValidationModel):
    """Every raw engine result produced from one frozen experiment."""

    baseline: BacktestResult
    benchmark: BacktestResult
    parameter_variants: tuple[CompletedVariantRun, ...] = ()
    transaction_cost_variants: tuple[CompletedVariantRun, ...] = ()
    execution_delay_variants: tuple[CompletedVariantRun, ...] = ()
    subperiods: tuple[CompletedVariantRun, ...] = ()

    @model_validator(mode="after")
    def runs_have_expected_kinds_and_unique_ids(self) -> CompletedRuns:
        if self.baseline.run_kind != RunKind.BASELINE:
            raise ValueError("completed baseline must have run_kind baseline")
        if self.benchmark.run_kind != RunKind.BENCHMARK:
            raise ValueError("completed benchmark must have run_kind benchmark")
        groups = (
            (self.parameter_variants, RunKind.PARAMETER, "parameter"),
            (self.transaction_cost_variants, RunKind.COST, "cost"),
            (self.execution_delay_variants, RunKind.DELAY, "delay"),
            (self.subperiods, RunKind.SUBPERIOD, "subperiod"),
        )
        run_ids = [self.baseline.run_id, self.benchmark.run_id]
        for entries, expected_kind, label in groups:
            variant_ids = [entry.variant_id for entry in entries]
            if len(variant_ids) != len(set(variant_ids)):
                raise ValueError(f"completed {label} variant IDs must be unique")
            if any(entry.result.run_kind != expected_kind for entry in entries):
                raise ValueError(f"completed {label} result has an invalid run kind")
            run_ids.extend(entry.result.run_id for entry in entries)
        if len(run_ids) != len(set(run_ids)):
            raise ValueError("completed run IDs must be unique")
        return self


class ExperimentAttempt(FrozenValidationModel):
    """One acquisition or execution attempt for a frozen specification."""

    phase: Literal["acquisition", "execution"]
    attempt_number: int = Field(ge=1)
    status: Literal["succeeded", "failed"]
    error_type: str | None = None
    message: str | None = None

    @model_validator(mode="after")
    def failure_details_match_status(self) -> ExperimentAttempt:
        if self.status == "succeeded" and (
            self.error_type is not None or self.message is not None
        ):
            raise ValueError("successful attempts cannot include an error")
        if self.status == "failed" and not self.message:
            raise ValueError("failed attempts must include a message")
        return self


class ExperimentFailure(FrozenValidationModel):
    """Structured reason an experiment could not yield complete evidence."""

    stage: Literal["acquisition", "execution"]
    error_type: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ValidationExperimentResult(FrozenValidationModel):
    """A complete immutable experiment or a structured insufficient result."""

    experiment_id: str = Field(min_length=1)
    hypothesis_id: str = Field(min_length=1)
    frozen_spec: ExperimentSpec
    spec_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: Literal["completed", "insufficient_evidence"]
    data_snapshot: MarketDataSnapshotMetadata | None = None
    completed_runs: CompletedRuns | None = None
    evidence: ValidationEvidence | None = None
    warnings: tuple[str, ...] = ()
    attempt_history: tuple[ExperimentAttempt, ...]
    failure: ExperimentFailure | None = None

    @model_validator(mode="after")
    def result_matches_its_frozen_spec(self) -> ValidationExperimentResult:
        if self.experiment_id != self.frozen_spec.experiment_id:
            raise ValueError("experiment_id must match frozen_spec")
        if self.hypothesis_id != self.frozen_spec.hypothesis_id:
            raise ValueError("hypothesis_id must match frozen_spec")
        if self.spec_hash != self.frozen_spec.spec_hash:
            raise ValueError("spec_hash must match frozen_spec")
        complete = (
            self.data_snapshot is not None
            and self.completed_runs is not None
            and self.evidence is not None
        )
        if self.status == "completed":
            if not complete or self.failure is not None:
                raise ValueError(
                    "completed experiments require full evidence and no failure"
                )
            if self.evidence.experiment.data_hash != self.data_snapshot.data_hash:
                raise ValueError("evidence data_hash must match data_snapshot")
        elif (
            self.completed_runs is not None
            or self.evidence is not None
            or self.failure is None
        ):
            raise ValueError(
                "insufficient evidence results cannot contain partial core evidence"
            )
        return self


class InvestigatorConclusion(FrozenValidationModel):
    """An investigator conclusion whose evidence paths are validated later."""

    conclusion_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    importance: Literal["primary", "supporting"]
    evidence_refs: tuple[str, ...] = Field(min_length=1)


class InvestigatorReport(FrozenValidationModel):
    """Validated final response shape for one investigator."""

    investigator: Literal["performance", "risk", "robustness"]
    conclusions: tuple[InvestigatorConclusion, ...] = Field(min_length=2, max_length=4)
    limitations: tuple[str, ...] = ()
    follow_up_recommendations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def conclusions_must_have_one_primary_and_unique_ids(self) -> InvestigatorReport:
        primary_count = sum(
            conclusion.importance == "primary" for conclusion in self.conclusions
        )
        if primary_count > 1:
            raise ValueError(
                "an investigator report may contain at most one primary conclusion"
            )
        conclusion_ids = [conclusion.conclusion_id for conclusion in self.conclusions]
        if len(conclusion_ids) != len(set(conclusion_ids)):
            raise ValueError("investigator conclusion IDs must be unique")
        return self


def strategy_code_digest(strategy_code: str) -> str:
    """Return the exact SHA-256 digest of frozen strategy source code."""
    return hashlib.sha256(strategy_code.encode("utf-8")).hexdigest()


def _validate_symbols(symbols: tuple[str, ...], *, field_name: str) -> None:
    if len(symbols) != len(set(symbols)):
        raise ValueError(f"{field_name} symbols must be unique")
    invalid = [symbol for symbol in symbols if not _SYMBOL_RE.fullmatch(symbol)]
    if invalid:
        raise ValueError(
            f"{field_name} contains invalid ticker symbol(s): {', '.join(invalid)}"
        )


def _validate_unique_ids(items: tuple, attribute: str, label: str) -> None:
    identifiers = [getattr(item, attribute) for item in items]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError(f"{label} IDs must be unique")
