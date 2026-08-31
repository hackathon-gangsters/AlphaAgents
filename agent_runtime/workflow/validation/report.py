"""Deterministic rendering payloads for completed validation reviews.

The report compiler deliberately has no dependency on the backtest engine or
calculation tools.  It validates and resolves evidence that already exists,
then applies the fixed presentation mapping from the Validation Team design.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, JsonValue, field_validator, model_validator

from agent_runtime.workflow.validation.models import (
    AttributionAnalysis,
    ConcentrationAnalysis,
    DrawdownEpisodeAnalysis,
    ExecutionComparison,
    FrozenValidationModel,
    InvestigatorReport,
    LiquidityCostAnalysis,
    RollingPerformanceAnalysis,
    SubperiodComparison,
    TailAnalysis,
    ValidationEvidence,
    ValidationExperimentResult,
    ValidationReviewResult,
    ValidationVerdict,
    VariantComparison,
    WorstPeriodAnalysis,
)
from agent_runtime.workflow.validation.references import (
    EvidenceReferenceValidationError,
    resolve_completed_evidence,
    validate_evidence_reference,
    validate_investigator_report,
    validate_validation_verdict,
)

ReportViewType = Literal[
    "metric_card",
    "line_chart",
    "bar_chart",
    "area_chart",
    "table",
]


class ReportCompilationError(ValueError):
    """A validated review cannot be deterministically turned into a report."""


class CompiledEvidenceView(FrozenValidationModel):
    """One uniquely cited evidence path in a frontend-renderable form."""

    experiment_id: str
    evidence_ref: str
    conclusion_ids: tuple[str, ...]
    view_type: ReportViewType
    data: JsonValue

    @field_validator("conclusion_ids")
    @classmethod
    def conclusion_ids_must_be_unique_and_trimmed(
        cls, conclusion_ids: tuple[str, ...]
    ) -> tuple[str, ...]:
        if not conclusion_ids:
            raise ValueError("report views must cite at least one conclusion")
        if any(not conclusion_id.strip() for conclusion_id in conclusion_ids):
            raise ValueError("report conclusion IDs must be non-empty")
        if any(
            conclusion_id != conclusion_id.strip() for conclusion_id in conclusion_ids
        ):
            raise ValueError(
                "report conclusion IDs cannot have leading or trailing whitespace"
            )
        if len(conclusion_ids) != len(set(conclusion_ids)):
            raise ValueError("report conclusion IDs must be unique per view")
        return conclusion_ids

    @property
    def kind(self) -> ReportViewType:
        """Compatibility-friendly short name for renderer dispatch."""
        return self.view_type

    @property
    def value(self) -> JsonValue:
        """Compatibility-friendly name for the resolved evidence payload."""
        return self.data


class CompiledChartView(FrozenValidationModel):
    """A standard, uncited chartable evidence view for the runtime workspace."""

    experiment_id: str
    evidence_ref: str
    view_type: Literal["line_chart", "area_chart", "bar_chart"]
    data: JsonValue


class CompiledValidationReport(FrozenValidationModel):
    """Immutable report payload that preserves the review's original narrative."""

    experiment_id: str
    investigator_reports: tuple[InvestigatorReport, ...] = ()
    verdict: ValidationVerdict
    views: tuple[CompiledEvidenceView, ...] = ()
    chart_views: tuple[CompiledChartView, ...] = ()

    @model_validator(mode="after")
    def views_must_exactly_cover_conclusion_references(
        self,
    ) -> CompiledValidationReport:
        citations = _conclusion_citations(self.investigator_reports)
        views_by_reference = {view.evidence_ref: view for view in self.views}
        if len(views_by_reference) != len(self.views):
            raise ValueError(
                "compiled report views must have unique evidence references"
            )
        if set(views_by_reference) != set(citations):
            raise ValueError(
                "compiled report views must exactly cover cited evidence references"
            )
        for evidence_ref, conclusion_ids in citations.items():
            view = views_by_reference[evidence_ref]
            if view.experiment_id != self.experiment_id:
                raise ValueError("compiled view experiment_id must match the report")
            if view.conclusion_ids != conclusion_ids:
                raise ValueError(
                    "compiled view conclusion IDs must match its evidence citations"
                )
        chart_references = [view.evidence_ref for view in self.chart_views]
        if len(chart_references) != len(set(chart_references)):
            raise ValueError("compiled chart views must have unique evidence references")
        if any(view.experiment_id != self.experiment_id for view in self.chart_views):
            raise ValueError("compiled chart view experiment_id must match the report")
        return self


def compile_validation_report(
    review_or_experiment: ValidationReviewResult | ValidationExperimentResult,
    investigator_reports: Sequence[InvestigatorReport] | None = None,
    verdict: ValidationVerdict | None = None,
) -> CompiledValidationReport:
    """Compile a review into fixed views without calculating or rewriting data.

    Passing a :class:`ValidationReviewResult` is the normal Phase-6 entrypoint.
    The explicit experiment/reports/verdict form is also supported for the
    Phase-7 workflow boundary, which already carries those three artifacts.
    """

    experiment, reports, validated_verdict = _review_parts(
        review_or_experiment, investigator_reports, verdict
    )
    if experiment.status == "insufficient_evidence":
        if (
            reports
            or validated_verdict.conclusion_refs
            or validated_verdict.evidence_refs
        ):
            raise ReportCompilationError(
                "insufficient-evidence reports cannot contain evidence references"
            )
        return CompiledValidationReport(
            experiment_id=experiment.experiment_id,
            investigator_reports=reports,
            verdict=validated_verdict,
        )

    try:
        evidence = resolve_completed_evidence(
            experiment, experiment_id=experiment.experiment_id
        )
        validated_reports = tuple(
            validate_investigator_report(
                report, experiment, experiment_id=experiment.experiment_id
            )
            for report in reports
        )
        validated_verdict = validate_validation_verdict(
            validated_verdict,
            experiment,
            validated_reports,
            experiment_id=experiment.experiment_id,
        )
    except EvidenceReferenceValidationError as exc:
        raise ReportCompilationError(str(exc)) from exc

    citations = _conclusion_citations(validated_reports)
    views = _compile_cited_views(
        evidence,
        experiment_id=experiment.experiment_id,
        citations=citations,
    )
    chart_views = _compile_core_chart_views(
        evidence,
        experiment_id=experiment.experiment_id,
    )
    return CompiledValidationReport(
        experiment_id=experiment.experiment_id,
        investigator_reports=validated_reports,
        verdict=validated_verdict,
        views=views,
        chart_views=chart_views,
    )


def compile_investigator_views(
    experiment: ValidationExperimentResult,
    report: InvestigatorReport,
) -> tuple[CompiledEvidenceView, ...]:
    """Compile one investigator's cited views before the verdict is available."""
    try:
        evidence = resolve_completed_evidence(
            experiment, experiment_id=experiment.experiment_id
        )
        validated_report = validate_investigator_report(
            report, experiment, experiment_id=experiment.experiment_id
        )
    except EvidenceReferenceValidationError as exc:
        raise ReportCompilationError(str(exc)) from exc
    return _compile_cited_views(
        evidence,
        experiment_id=experiment.experiment_id,
        citations=_conclusion_citations((validated_report,)),
    )


def compile_core_chart_views(
    experiment: ValidationExperimentResult,
) -> tuple[CompiledChartView, ...]:
    """Compile always-available core evidence charts without resampling."""
    try:
        evidence = resolve_completed_evidence(
            experiment, experiment_id=experiment.experiment_id
        )
    except EvidenceReferenceValidationError as exc:
        raise ReportCompilationError(str(exc)) from exc
    return _compile_core_chart_views(evidence, experiment_id=experiment.experiment_id)


def resolve_evidence_reference(
    source: ValidationExperimentResult | ValidationEvidence,
    evidence_ref: str,
    *,
    experiment_id: str | None = None,
) -> JsonValue:
    """Resolve one allowed canonical path to its JSON-safe existing value.

    This function is intentionally a lookup only.  It does not aggregate,
    format, rank, or otherwise calculate over the resolved evidence.
    """

    try:
        evidence = resolve_completed_evidence(source, experiment_id=experiment_id)
        validate_evidence_reference(evidence_ref, evidence, experiment_id=experiment_id)
    except EvidenceReferenceValidationError as exc:
        raise ReportCompilationError(str(exc)) from exc
    return _json_value(_resolve_validated_reference(evidence, evidence_ref))


def view_type_for_evidence_reference(evidence_ref: str) -> ReportViewType:
    """Return the one fixed renderer type permitted for an evidence reference."""

    if evidence_ref.startswith("performance.metrics."):
        return "metric_card"
    if evidence_ref == "performance.cumulative_returns":
        return "line_chart"
    if evidence_ref.startswith("performance.attribution."):
        return "bar_chart"
    if evidence_ref.startswith("performance.rolling."):
        return "line_chart"
    if evidence_ref.startswith("performance.concentration."):
        return "bar_chart"
    if evidence_ref.startswith("risk.metrics.") or evidence_ref.startswith(
        "risk.tail."
    ):
        return "metric_card"
    if evidence_ref == "risk.drawdown_series":
        return "area_chart"
    if evidence_ref.startswith("risk.drawdown_episodes."):
        return "table"
    if evidence_ref.startswith("risk.worst_periods."):
        return "bar_chart"
    if evidence_ref == "robustness.variants":
        return "bar_chart"
    if evidence_ref == "robustness.subperiods":
        return "table"
    if evidence_ref == "robustness.baseline_liquidity_model":
        return "table"
    if evidence_ref == "robustness.execution_assumptions":
        return "bar_chart"
    if evidence_ref == "robustness.liquidity_costs.by_symbol":
        return "bar_chart"
    if evidence_ref.startswith("robustness.parameter_comparison."):
        return "bar_chart"
    if evidence_ref.startswith("robustness.subperiod_comparison."):
        return "bar_chart"
    if evidence_ref.startswith("robustness.execution_comparison."):
        return "bar_chart"
    if evidence_ref in {"experiment.warnings", "experiment.limitations"}:
        return "table"
    if evidence_ref.startswith("experiment."):
        return "metric_card"
    raise ReportCompilationError(
        f"no fixed report view mapping exists for evidence reference: {evidence_ref}"
    )


def _review_parts(
    review_or_experiment: ValidationReviewResult | ValidationExperimentResult,
    investigator_reports: Sequence[InvestigatorReport] | None,
    verdict: ValidationVerdict | None,
) -> tuple[
    ValidationExperimentResult, tuple[InvestigatorReport, ...], ValidationVerdict
]:
    if isinstance(review_or_experiment, ValidationReviewResult):
        if investigator_reports is not None or verdict is not None:
            raise TypeError(
                "investigator_reports and verdict are not accepted with a review result"
            )
        return (
            review_or_experiment.experiment,
            review_or_experiment.investigator_reports,
            review_or_experiment.verdict,
        )
    if investigator_reports is None or verdict is None:
        raise TypeError(
            "an experiment requires investigator_reports and verdict to compile a report"
        )
    return review_or_experiment, tuple(investigator_reports), verdict


def _conclusion_citations(
    reports: Sequence[InvestigatorReport],
) -> dict[str, tuple[str, ...]]:
    conclusion_ids_by_reference: dict[str, set[str]] = {}
    for report in reports:
        for conclusion in report.conclusions:
            for evidence_ref in conclusion.evidence_refs:
                conclusion_ids_by_reference.setdefault(evidence_ref, set()).add(
                    conclusion.conclusion_id
                )
    return {
        evidence_ref: tuple(sorted(conclusion_ids))
        for evidence_ref, conclusion_ids in conclusion_ids_by_reference.items()
    }


def _compile_cited_views(
    evidence: ValidationEvidence,
    *,
    experiment_id: str,
    citations: dict[str, tuple[str, ...]],
) -> tuple[CompiledEvidenceView, ...]:
    return tuple(
        CompiledEvidenceView(
            experiment_id=experiment_id,
            evidence_ref=evidence_ref,
            conclusion_ids=conclusion_ids,
            view_type=view_type_for_evidence_reference(evidence_ref),
            data=_json_value(_resolve_validated_reference(evidence, evidence_ref)),
        )
        for evidence_ref, conclusion_ids in sorted(citations.items())
    )


def _compile_core_chart_views(
    evidence: ValidationEvidence,
    *,
    experiment_id: str,
) -> tuple[CompiledChartView, ...]:
    references: list[tuple[str, Literal["line_chart", "area_chart", "bar_chart"]]] = [
        ("performance.cumulative_returns", "line_chart"),
        ("risk.drawdown_series", "area_chart"),
    ]
    if evidence.robustness.variants:
        references.append(("robustness.variants", "bar_chart"))
    if evidence.robustness.subperiods:
        references.append(("robustness.subperiods", "bar_chart"))
    if evidence.robustness.execution_assumptions:
        references.append(("robustness.execution_assumptions", "bar_chart"))
    return tuple(
        CompiledChartView(
            experiment_id=experiment_id,
            evidence_ref=reference,
            view_type=view_type,
            data=_json_value(_resolve_validated_reference(evidence, reference)),
        )
        for reference, view_type in references
    )


def _resolve_validated_reference(
    evidence: ValidationEvidence, evidence_ref: str
) -> object:
    """Resolve a path already admitted by the canonical reference allowlist."""

    if evidence_ref.startswith("experiment."):
        return getattr(evidence.experiment, evidence_ref.removeprefix("experiment."))
    if evidence_ref.startswith("performance.metrics."):
        return getattr(
            evidence.performance.metrics,
            evidence_ref.removeprefix("performance.metrics."),
        )
    if evidence_ref == "performance.cumulative_returns":
        return evidence.performance.cumulative_returns
    if evidence_ref.startswith("performance.attribution."):
        return _one_matching_analysis(
            evidence.performance.attribution_analyses,
            "dimension",
            evidence_ref.removeprefix("performance.attribution.").removeprefix("by_"),
        )
    if evidence_ref.startswith("performance.rolling.window_"):
        return _one_matching_analysis(
            evidence.performance.rolling_analyses,
            "window_days",
            _suffix_integer(evidence_ref, "performance.rolling.window_"),
        )
    if evidence_ref.startswith("performance.concentration.top_"):
        return _one_matching_analysis(
            evidence.performance.concentration_analyses,
            "top_n",
            _suffix_integer(evidence_ref, "performance.concentration.top_"),
        )
    if evidence_ref.startswith("risk.metrics."):
        return getattr(
            evidence.risk.metrics, evidence_ref.removeprefix("risk.metrics.")
        )
    if evidence_ref == "risk.drawdown_series":
        return evidence.risk.drawdown_series
    if evidence_ref.startswith("risk.drawdown_episodes.top_"):
        return _one_matching_analysis(
            evidence.risk.drawdown_analyses,
            "top_n",
            _suffix_integer(evidence_ref, "risk.drawdown_episodes.top_"),
        )
    if evidence_ref.startswith("risk.tail.confidence_"):
        return _one_matching_analysis(
            evidence.risk.tail_analyses,
            "confidence",
            _suffix_integer(evidence_ref, "risk.tail.confidence_") / 100,
        )
    if evidence_ref.startswith("risk.worst_periods.window_"):
        return _resolve_worst_period_analysis(evidence, evidence_ref)
    if evidence_ref == "robustness.variants":
        return evidence.robustness.variants
    if evidence_ref == "robustness.subperiods":
        return evidence.robustness.subperiods
    if evidence_ref == "robustness.baseline_liquidity_model":
        return evidence.robustness.baseline_liquidity_model
    if evidence_ref == "robustness.execution_assumptions":
        return evidence.robustness.execution_assumptions
    if evidence_ref == "robustness.liquidity_costs.by_symbol":
        return _single_liquidity_cost_analysis(evidence)
    if evidence_ref.startswith("robustness.parameter_comparison."):
        return _one_matching_analysis(
            evidence.robustness.parameter_comparisons,
            "metric",
            evidence_ref.removeprefix("robustness.parameter_comparison."),
        )
    if evidence_ref.startswith("robustness.subperiod_comparison."):
        return _one_matching_analysis(
            evidence.robustness.subperiod_comparisons,
            "metric",
            evidence_ref.removeprefix("robustness.subperiod_comparison."),
        )
    if evidence_ref.startswith("robustness.execution_comparison."):
        return _one_matching_analysis(
            evidence.robustness.execution_comparisons,
            "metric",
            evidence_ref.removeprefix("robustness.execution_comparison."),
        )
    raise ReportCompilationError(
        f"could not resolve allowed evidence reference: {evidence_ref}"
    )


def _resolve_worst_period_analysis(
    evidence: ValidationEvidence, evidence_ref: str
) -> WorstPeriodAnalysis:
    prefix = "risk.worst_periods.window_"
    try:
        window, top_n = evidence_ref.removeprefix(prefix).split(".top_", maxsplit=1)
        return _one_matching_analysis(
            evidence.risk.worst_period_analyses,
            ("window_days", "top_n"),
            (int(window), int(top_n)),
        )
    except ValueError as exc:
        raise ReportCompilationError(
            f"invalid worst-period evidence reference: {evidence_ref}"
        ) from exc


def _single_liquidity_cost_analysis(
    evidence: ValidationEvidence,
) -> LiquidityCostAnalysis:
    analyses = evidence.robustness.liquidity_cost_analyses
    if len(analyses) != 1:
        raise ReportCompilationError(
            "liquidity-cost evidence requires exactly one registered analysis"
        )
    return analyses[0]


def _one_matching_analysis(
    analyses: Sequence[
        AttributionAnalysis
        | ConcentrationAnalysis
        | DrawdownEpisodeAnalysis
        | ExecutionComparison
        | RollingPerformanceAnalysis
        | LiquidityCostAnalysis
        | SubperiodComparison
        | TailAnalysis
        | VariantComparison
        | WorstPeriodAnalysis
    ],
    attribute: str | tuple[str, str],
    expected_value: object,
) -> object:
    if isinstance(attribute, tuple):
        matches = [
            analysis
            for analysis in analyses
            if tuple(getattr(analysis, name) for name in attribute) == expected_value
        ]
    else:
        matches = [
            analysis
            for analysis in analyses
            if getattr(analysis, attribute) == expected_value
        ]
    if len(matches) != 1:
        raise ReportCompilationError(
            "an allowed derived evidence reference must resolve to exactly one analysis"
        )
    return matches[0]


def _suffix_integer(evidence_ref: str, prefix: str) -> int:
    try:
        return int(evidence_ref.removeprefix(prefix))
    except ValueError as exc:
        raise ReportCompilationError(
            f"invalid integer selector in evidence reference: {evidence_ref}"
        ) from exc


def _json_value(value: object) -> JsonValue:
    """Convert existing Pydantic values and tuples without changing their meaning."""

    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, date | datetime):
        return value.isoformat()
    if value is None or isinstance(value, str | int | float | bool):
        return value
    raise ReportCompilationError(
        f"resolved evidence is not JSON-safe: {type(value).__name__}"
    )
