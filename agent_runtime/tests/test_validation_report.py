"""Phase 6 tests for deterministic evidence-to-view report compilation."""

from __future__ import annotations

import pytest

from agent_runtime.backtest import InMemoryHistoricalDataProvider
from agent_runtime.tests.test_validation_experiment import _bars, _spec
from agent_runtime.workflow.validation.context import ValidationRunContext
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.models import (
    InvestigatorReport,
    ValidationReviewResult,
    ValidationVerdict,
)
from agent_runtime.workflow.validation.report import (
    ReportCompilationError,
    compile_core_chart_views,
    compile_validation_report,
    resolve_evidence_reference,
)
from agent_runtime.workflow.validation.tools import ValidationInvestigatorTools


def _completed_result():
    return ValidationExperimentRunner(
        provider=InMemoryHistoricalDataProvider(_bars())
    ).run(_spec(experiment_id="phase-6-synthetic"))


def _reports() -> tuple[InvestigatorReport, ...]:
    return (
        InvestigatorReport(
            investigator="performance",
            conclusions=(
                {
                    "conclusion_id": "performance_return",
                    "text": "Performance conclusion one.",
                    "evidence_refs": (
                        "performance.metrics.total_return_pct",
                        "performance.cumulative_returns",
                    ),
                },
                {
                    "conclusion_id": "performance_excess",
                    "text": "Performance conclusion two.",
                    "evidence_refs": (
                        "performance.metrics.total_return_pct",
                        "performance.attribution.by_symbol",
                    ),
                },
            ),
        ),
        InvestigatorReport(
            investigator="risk",
            conclusions=(
                {
                    "conclusion_id": "risk_drawdown",
                    "text": "Risk conclusion one.",
                    "evidence_refs": (
                        "risk.metrics.max_drawdown_pct",
                        "risk.drawdown_series",
                    ),
                },
                {
                    "conclusion_id": "risk_tail",
                    "text": "Risk conclusion two.",
                    "evidence_refs": ("risk.tail.confidence_95",),
                },
            ),
        ),
        InvestigatorReport(
            investigator="robustness",
            conclusions=(
                {
                    "conclusion_id": "robustness_variants",
                    "text": "Robustness conclusion one.",
                    "evidence_refs": (
                        "robustness.variants",
                        "robustness.execution_assumptions",
                    ),
                },
                {
                    "conclusion_id": "robustness_comparison",
                    "text": "Robustness conclusion two.",
                    "evidence_refs": (
                        "robustness.parameter_comparison.sharpe_ratio",
                        "robustness.liquidity_costs.by_symbol",
                    ),
                },
            ),
        ),
    )


def _review() -> ValidationReviewResult:
    context = ValidationRunContext(_completed_result())
    tools = ValidationInvestigatorTools(context)
    tools.calculate_attribution(context.experiment_id)
    tools.calculate_tail_metrics(context.experiment_id, confidence=0.95)
    tools.compare_parameter_variants(context.experiment_id, metric="sharpe_ratio")
    tools.summarize_liquidity_costs(context.experiment_id)
    reports = _reports()
    return ValidationReviewResult(
        experiment=context.result,
        investigator_reports=reports,
        verdict=ValidationVerdict(
            outcome="MIXED",
            reasoning="The completed evidence has mixed implications.",
            conclusion_refs=(
                "performance_return",
                "risk_drawdown",
                "robustness_variants",
            ),
            evidence_refs=(
                "performance.metrics.total_return_pct",
                "risk.metrics.max_drawdown_pct",
                "robustness.variants",
            ),
        ),
    )


def test_compiler_resolves_fixed_views_and_deduplicates_citations():
    review = _review()

    report = compile_validation_report(review)

    assert report.experiment_id == review.experiment.experiment_id
    assert report.investigator_reports == review.investigator_reports
    assert report.verdict == review.verdict
    assert [view.evidence_ref for view in report.views] == sorted(
        {
            reference
            for investigator_report in review.investigator_reports
            for conclusion in investigator_report.conclusions
            for reference in conclusion.evidence_refs
        }
    )
    total_return_view = next(
        view
        for view in report.views
        if view.evidence_ref == "performance.metrics.total_return_pct"
    )
    assert total_return_view.view_type == "metric_card"
    assert total_return_view.conclusion_ids == (
        "performance_excess",
        "performance_return",
    )
    assert (
        total_return_view.data
        == review.experiment.evidence.performance.metrics.total_return_pct
    )  # type: ignore[union-attr]
    assert (
        next(
            view
            for view in report.views
            if view.evidence_ref == "performance.cumulative_returns"
        ).view_type
        == "line_chart"
    )
    assert (
        next(
            view for view in report.views if view.evidence_ref == "risk.drawdown_series"
        ).view_type
        == "area_chart"
    )
    assert (
        next(
            view
            for view in report.views
            if view.evidence_ref == "risk.tail.confidence_95"
        ).view_type
        == "metric_card"
    )
    assert (
        next(
            view for view in report.views if view.evidence_ref == "robustness.variants"
        ).view_type
        == "bar_chart"
    )
    assert (
        next(
            view
            for view in report.views
            if view.evidence_ref == "robustness.liquidity_costs.by_symbol"
        ).view_type
        == "bar_chart"
    )
    assert (
        next(
            view
            for view in report.views
            if view.evidence_ref == "robustness.execution_assumptions"
        ).view_type
        == "bar_chart"
    )


def test_compiler_is_deterministic_and_returns_existing_series_unchanged():
    review = _review()

    first = compile_validation_report(review)
    second = compile_validation_report(review)
    cumulative_returns = resolve_evidence_reference(
        review.experiment, "performance.cumulative_returns"
    )

    assert first == second
    assert cumulative_returns == [
        point.model_dump(mode="json")
        for point in review.experiment.evidence.performance.cumulative_returns  # type: ignore[union-attr]
    ]


def test_core_chart_views_preserve_completed_evidence_without_sampling():
    review = _review()

    chart_views = compile_core_chart_views(review.experiment)
    report = compile_validation_report(review)

    assert report.chart_views == chart_views
    assert [view.evidence_ref for view in chart_views[:2]] == [
        "performance.cumulative_returns",
        "risk.drawdown_series",
    ]
    assert chart_views[0].data == [
        point.model_dump(mode="json")
        for point in review.experiment.evidence.performance.cumulative_returns  # type: ignore[union-attr]
    ]
    assert chart_views[1].data == [
        point.model_dump(mode="json")
        for point in review.experiment.evidence.risk.drawdown_series  # type: ignore[union-attr]
    ]


def test_resolver_supports_every_registered_derived_analysis_path():
    context = ValidationRunContext(_completed_result())
    tools = ValidationInvestigatorTools(context)
    derived_references = (
        tools.calculate_attribution(context.experiment_id).evidence_ref,
        tools.calculate_rolling_performance(context.experiment_id, 21).evidence_ref,
        tools.calculate_concentration(context.experiment_id, 2).evidence_ref,
        tools.calculate_drawdown_episodes(context.experiment_id, 2).evidence_ref,
        tools.calculate_tail_metrics(context.experiment_id, 0.95).evidence_ref,
        tools.calculate_worst_periods(context.experiment_id, 5, 2).evidence_ref,
        tools.compare_parameter_variants(context.experiment_id).evidence_ref,
        tools.compare_subperiods(context.experiment_id).evidence_ref,
        tools.compare_execution_assumptions(context.experiment_id).evidence_ref,
        tools.summarize_liquidity_costs(context.experiment_id).evidence_ref,
    )

    resolved = [
        resolve_evidence_reference(context.result, reference)
        for reference in derived_references
    ]

    assert all(value is not None for value in resolved)


def test_unknown_path_fails_compilation_instead_of_being_omitted():
    review = _review()
    invalid_performance = review.investigator_reports[0].model_copy(
        update={
            "conclusions": (
                review.investigator_reports[0]
                .conclusions[0]
                .model_copy(
                    update={"evidence_refs": ("performance.metrics.not_real",)}
                ),
                review.investigator_reports[0].conclusions[1],
            )
        }
    )
    invalid_review = review.model_copy(
        update={
            "investigator_reports": (
                invalid_performance,
                *review.investigator_reports[1:],
            )
        }
    )

    with pytest.raises(ReportCompilationError, match="not allowed"):
        compile_validation_report(invalid_review)
