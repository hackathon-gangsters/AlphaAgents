"""Job-local state for safe, append-only validation investigator analyses."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from threading import RLock

from agent_runtime.workflow.validation.models import (
    AttributionAnalysis,
    ConcentrationAnalysis,
    DerivedAnalysis,
    DrawdownEpisodeAnalysis,
    ExecutionComparison,
    LiquidityCostAnalysis,
    RollingPerformanceAnalysis,
    SubperiodComparison,
    TailAnalysis,
    ValidationEvidence,
    ValidationExperimentResult,
    VariantComparison,
    WorstPeriodAnalysis,
)


class ValidationRunContextError(ValueError):
    """A caller attempted an operation outside a completed validation run."""


class ValidationRunContext:
    """One completed experiment plus append-only derived evidence.

    The original experiment result and core evidence are never mutated.  Each
    append returns a new immutable evidence view, while this context retains
    only the derived analyses needed for the current workflow job.
    """

    def __init__(self, result: ValidationExperimentResult) -> None:
        if (
            result.status != "completed"
            or result.evidence is None
            or result.completed_runs is None
        ):
            raise ValidationRunContextError(
                "derived calculations require a completed validation experiment"
            )
        self._result = result
        self._core_evidence = _core_only_evidence(result.evidence)
        self._attribution_analyses = result.evidence.performance.attribution_analyses
        self._rolling_analyses = result.evidence.performance.rolling_analyses
        self._concentration_analyses = (
            result.evidence.performance.concentration_analyses
        )
        self._drawdown_analyses = result.evidence.risk.drawdown_analyses
        self._tail_analyses = result.evidence.risk.tail_analyses
        self._worst_period_analyses = result.evidence.risk.worst_period_analyses
        self._parameter_comparisons = result.evidence.robustness.parameter_comparisons
        self._subperiod_comparisons = result.evidence.robustness.subperiod_comparisons
        self._execution_comparisons = result.evidence.robustness.execution_comparisons
        self._liquidity_cost_analyses = result.evidence.robustness.liquidity_cost_analyses
        self._analyses_by_id: dict[str, DerivedAnalysis] = {}
        self._lock = RLock()

        for name, analyses in (
            ("attribution", self._attribution_analyses),
            ("rolling_performance", self._rolling_analyses),
            ("concentration", self._concentration_analyses),
            ("drawdown_episodes", self._drawdown_analyses),
            ("tail_metrics", self._tail_analyses),
            ("worst_periods", self._worst_period_analyses),
            ("parameter_variants", self._parameter_comparisons),
            ("subperiods", self._subperiod_comparisons),
            ("execution_assumptions", self._execution_comparisons),
            ("liquidity_costs", self._liquidity_cost_analyses),
        ):
            for analysis in analyses:
                self._validate_analysis_identity(name, analysis)
                if analysis.analysis_id in self._analyses_by_id:
                    raise ValidationRunContextError(
                        "derived analysis IDs must be unique within an experiment"
                    )
                self._analyses_by_id[analysis.analysis_id] = analysis

    @property
    def experiment_id(self) -> str:
        """The only experiment this context permits investigator tools to read."""
        return self._result.experiment_id

    @property
    def spec_hash(self) -> str:
        """The frozen specification hash used in every derived-analysis ID."""
        return self._result.spec_hash

    @property
    def core_evidence(self) -> ValidationEvidence:
        """Return core experiment evidence with every derived collection empty."""
        return self._core_evidence

    @property
    def evidence(self) -> ValidationEvidence:
        """Return an immutable view containing the current appended analyses."""
        with self._lock:
            return _evidence_with_derived(
                self._core_evidence,
                attribution_analyses=self._attribution_analyses,
                rolling_analyses=self._rolling_analyses,
                concentration_analyses=self._concentration_analyses,
                drawdown_analyses=self._drawdown_analyses,
                tail_analyses=self._tail_analyses,
                worst_period_analyses=self._worst_period_analyses,
                parameter_comparisons=self._parameter_comparisons,
                subperiod_comparisons=self._subperiod_comparisons,
                execution_comparisons=self._execution_comparisons,
                liquidity_cost_analyses=self._liquidity_cost_analyses,
            )

    @property
    def result(self) -> ValidationExperimentResult:
        """Return a result view with appended evidence and untouched raw runs."""
        return self._result.model_copy(update={"evidence": self.evidence})

    def get_completed_experiment(
        self, experiment_id: str
    ) -> ValidationExperimentResult:
        """Resolve the one completed frozen experiment available to this job."""
        if experiment_id != self.experiment_id:
            raise ValidationRunContextError(
                "this validation context does not contain the requested experiment_id"
            )
        return self.result

    def derive_analysis_id(
        self,
        calculation_name: str,
        parameters: Mapping[str, str | bool | int | float],
        source_evidence_paths: tuple[str, ...],
    ) -> str:
        """Return a reproducible ID for one constrained derived calculation."""
        return derive_analysis_id(
            calculation_name=calculation_name,
            experiment_id=self.experiment_id,
            spec_hash=self.spec_hash,
            parameters=parameters,
            source_evidence_paths=source_evidence_paths,
        )

    def append_rolling_analysis(
        self, analysis: RollingPerformanceAnalysis
    ) -> RollingPerformanceAnalysis:
        """Append or reuse a rolling-performance analysis."""
        with self._lock:
            existing, appended = self._append("rolling_performance", analysis)
            if not isinstance(existing, RollingPerformanceAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._rolling_analyses = (*self._rolling_analyses, analysis)
            return existing

    def append_attribution_analysis(
        self, analysis: AttributionAnalysis
    ) -> AttributionAnalysis:
        """Append or reuse symbol-level baseline attribution."""
        with self._lock:
            existing, appended = self._append("attribution", analysis)
            if not isinstance(existing, AttributionAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._attribution_analyses = (*self._attribution_analyses, analysis)
            return existing

    def append_concentration_analysis(
        self, analysis: ConcentrationAnalysis
    ) -> ConcentrationAnalysis:
        """Append or reuse the requested baseline concentration analysis."""
        with self._lock:
            existing, appended = self._append("concentration", analysis)
            if not isinstance(existing, ConcentrationAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._concentration_analyses = (
                    *self._concentration_analyses,
                    analysis,
                )
            return existing

    def append_drawdown_analysis(
        self, analysis: DrawdownEpisodeAnalysis
    ) -> DrawdownEpisodeAnalysis:
        """Append or reuse a drawdown-episode analysis."""
        with self._lock:
            existing, appended = self._append("drawdown_episodes", analysis)
            if not isinstance(existing, DrawdownEpisodeAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._drawdown_analyses = (*self._drawdown_analyses, analysis)
            return existing

    def append_execution_comparison(
        self, analysis: ExecutionComparison
    ) -> ExecutionComparison:
        """Append or reuse an execution-assumption comparison."""
        with self._lock:
            existing, appended = self._append("execution_assumptions", analysis)
            if not isinstance(existing, ExecutionComparison):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._execution_comparisons = (*self._execution_comparisons, analysis)
            return existing

    def append_liquidity_cost_analysis(
        self, analysis: LiquidityCostAnalysis
    ) -> LiquidityCostAnalysis:
        """Append or reuse a baseline modeled-liquidity cost analysis."""
        with self._lock:
            existing, appended = self._append("liquidity_costs", analysis)
            if not isinstance(existing, LiquidityCostAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._liquidity_cost_analyses = (
                    *self._liquidity_cost_analyses,
                    analysis,
                )
            return existing

    def append_tail_analysis(self, analysis: TailAnalysis) -> TailAnalysis:
        """Append or reuse a historical daily-return tail analysis."""
        with self._lock:
            existing, appended = self._append("tail_metrics", analysis)
            if not isinstance(existing, TailAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._tail_analyses = (*self._tail_analyses, analysis)
            return existing

    def append_worst_period_analysis(
        self, analysis: WorstPeriodAnalysis
    ) -> WorstPeriodAnalysis:
        """Append or reuse the requested worst-period analysis."""
        with self._lock:
            existing, appended = self._append("worst_periods", analysis)
            if not isinstance(existing, WorstPeriodAnalysis):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._worst_period_analyses = (*self._worst_period_analyses, analysis)
            return existing

    def append_parameter_comparison(
        self, analysis: VariantComparison
    ) -> VariantComparison:
        """Append or reuse a completed parameter-variant comparison."""
        with self._lock:
            existing, appended = self._append("parameter_variants", analysis)
            if not isinstance(existing, VariantComparison):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._parameter_comparisons = (*self._parameter_comparisons, analysis)
            return existing

    def append_subperiod_comparison(
        self, analysis: SubperiodComparison
    ) -> SubperiodComparison:
        """Append or reuse a completed subperiod comparison."""
        with self._lock:
            existing, appended = self._append("subperiods", analysis)
            if not isinstance(existing, SubperiodComparison):
                raise ValidationRunContextError(
                    "analysis ID belongs to another analysis type"
                )
            if appended:
                self._subperiod_comparisons = (*self._subperiod_comparisons, analysis)
            return existing

    def _append(
        self, calculation_name: str, analysis: DerivedAnalysis
    ) -> tuple[DerivedAnalysis, bool]:
        self._validate_analysis_identity(calculation_name, analysis)
        existing = self._analyses_by_id.get(analysis.analysis_id)
        if existing is not None:
            return existing, False
        self._analyses_by_id[analysis.analysis_id] = analysis
        return analysis, True

    def _validate_analysis_identity(
        self, calculation_name: str, analysis: DerivedAnalysis
    ) -> None:
        expected_id = self.derive_analysis_id(
            calculation_name,
            {parameter.name: parameter.value for parameter in analysis.parameters},
            analysis.source_evidence_paths,
        )
        if analysis.analysis_id != expected_id:
            raise ValidationRunContextError(
                "derived analysis_id does not match its experiment, parameters, and sources"
            )


def derive_analysis_id(
    *,
    calculation_name: str,
    experiment_id: str,
    spec_hash: str,
    parameters: Mapping[str, str | bool | int | float],
    source_evidence_paths: tuple[str, ...],
) -> str:
    """Hash the complete deterministic identity of a derived calculation."""
    if not calculation_name.strip():
        raise ValidationRunContextError("calculation_name must be non-empty")
    if not experiment_id.strip() or not spec_hash.strip():
        raise ValidationRunContextError("experiment identity must be non-empty")
    if any(not name.strip() for name in parameters):
        raise ValidationRunContextError("analysis parameter names must be non-empty")
    for value in parameters.values():
        if not isinstance(value, str | bool | int | float):
            raise ValidationRunContextError(
                "derived analysis parameters must be scalar values"
            )
        if isinstance(value, float) and not math.isfinite(value):
            raise ValidationRunContextError(
                "derived analysis parameters must be finite"
            )
        if isinstance(value, str) and not value.strip():
            raise ValidationRunContextError(
                "string derived analysis parameters must be non-empty"
            )
    if any(not path.strip() for path in source_evidence_paths):
        raise ValidationRunContextError("source evidence paths must be non-empty")
    if len(source_evidence_paths) != len(set(source_evidence_paths)):
        raise ValidationRunContextError("source evidence paths must be unique")

    canonical_payload = {
        "calculation_name": calculation_name,
        "experiment_id": experiment_id,
        "parameters": {name: parameters[name] for name in sorted(parameters)},
        "source_evidence_paths": sorted(source_evidence_paths),
        "spec_hash": spec_hash,
    }
    try:
        payload = json.dumps(
            canonical_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValidationRunContextError(
            "derived analysis parameters must be JSON-safe finite scalar values"
        ) from exc
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _core_only_evidence(evidence: ValidationEvidence) -> ValidationEvidence:
    performance = evidence.performance.model_copy(
        update={
            "attribution_analyses": (),
            "rolling_analyses": (),
            "concentration_analyses": (),
        }
    )
    risk = evidence.risk.model_copy(
        update={
            "drawdown_analyses": (),
            "tail_analyses": (),
            "worst_period_analyses": (),
        }
    )
    robustness = evidence.robustness.model_copy(
        update={
            "parameter_comparisons": (),
            "subperiod_comparisons": (),
            "execution_comparisons": (),
            "liquidity_cost_analyses": (),
        }
    )
    return evidence.model_copy(
        update={
            "performance": performance,
            "risk": risk,
            "robustness": robustness,
        }
    )


def _evidence_with_derived(
    core_evidence: ValidationEvidence,
    *,
    attribution_analyses: tuple[AttributionAnalysis, ...],
    rolling_analyses: tuple[RollingPerformanceAnalysis, ...],
    concentration_analyses: tuple[ConcentrationAnalysis, ...],
    drawdown_analyses: tuple[DrawdownEpisodeAnalysis, ...],
    tail_analyses: tuple[TailAnalysis, ...],
    worst_period_analyses: tuple[WorstPeriodAnalysis, ...],
    parameter_comparisons: tuple[VariantComparison, ...],
    subperiod_comparisons: tuple[SubperiodComparison, ...],
    execution_comparisons: tuple[ExecutionComparison, ...],
    liquidity_cost_analyses: tuple[LiquidityCostAnalysis, ...],
) -> ValidationEvidence:
    performance = core_evidence.performance.model_copy(
        update={
            "attribution_analyses": attribution_analyses,
            "rolling_analyses": rolling_analyses,
            "concentration_analyses": concentration_analyses,
        }
    )
    risk = core_evidence.risk.model_copy(
        update={
            "drawdown_analyses": drawdown_analyses,
            "tail_analyses": tail_analyses,
            "worst_period_analyses": worst_period_analyses,
        }
    )
    robustness = core_evidence.robustness.model_copy(
        update={
            "parameter_comparisons": parameter_comparisons,
            "subperiod_comparisons": subperiod_comparisons,
            "execution_comparisons": execution_comparisons,
            "liquidity_cost_analyses": liquidity_cost_analyses,
        }
    )
    return core_evidence.model_copy(
        update={
            "performance": performance,
            "risk": risk,
            "robustness": robustness,
        }
    )
