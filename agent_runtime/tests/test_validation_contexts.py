"""Phase 4 tests for compact investigator contexts and evidence references."""

from __future__ import annotations

import pytest

from agent_runtime.backtest import InMemoryHistoricalDataProvider
from agent_runtime.tests.test_validation_experiment import _bars, _spec
from agent_runtime.workflow.validation.context import ValidationRunContext
from agent_runtime.workflow.validation.contexts import (
    build_performance_context,
    build_risk_context,
    build_robustness_context,
)
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.models import InvestigatorReport
from agent_runtime.workflow.validation.references import (
    CORE_EVIDENCE_PATHS,
    EvidenceReferenceValidationError,
    allowed_evidence_references,
    validate_evidence_reference,
    validate_investigator_report,
    validate_tool_evidence_result,
)
from agent_runtime.workflow.validation.tools import ValidationInvestigatorTools


def _completed_result():
    return ValidationExperimentRunner(
        provider=InMemoryHistoricalDataProvider(_bars())
    ).run(_spec(experiment_id="phase-4-synthetic"))


def test_compact_contexts_keep_domain_scalars_and_replace_full_series():
    result = _completed_result()

    performance = build_performance_context(result)
    risk = build_risk_context(result)
    robustness = build_robustness_context(result)

    assert performance.experiment == result.evidence.experiment
    assert performance.performance.metrics == result.evidence.performance.metrics
    assert performance.performance.cumulative_returns.evidence_path == (
        "performance.cumulative_returns"
    )
    assert performance.performance.cumulative_returns.row_count == len(
        result.evidence.performance.cumulative_returns
    )
    assert len(performance.performance.cumulative_returns.preview) == 5
    assert not hasattr(performance, "risk")
    assert not hasattr(performance, "robustness")

    assert risk.experiment == result.evidence.experiment
    assert risk.risk.metrics == result.evidence.risk.metrics
    assert risk.risk.drawdown_series.evidence_path == "risk.drawdown_series"
    assert risk.risk.drawdown_series.row_count == len(
        result.evidence.risk.drawdown_series
    )
    assert len(risk.risk.drawdown_series.preview) == 5
    assert not hasattr(risk, "performance")
    assert not hasattr(risk, "robustness")

    assert robustness.experiment == result.evidence.experiment
    assert robustness.robustness.variants == result.evidence.robustness.variants
    assert robustness.robustness.subperiods == result.evidence.robustness.subperiods
    assert robustness.robustness.execution_assumptions == (
        result.evidence.robustness.execution_assumptions
    )
    assert not hasattr(robustness, "performance")
    assert not hasattr(robustness, "risk")

    performance_dump = performance.model_dump(mode="json")
    risk_dump = risk.model_dump(mode="json")
    assert (
        "cumulative_returns"
        not in performance_dump["performance"]["cumulative_returns"]
    )
    assert "drawdown_series" not in risk_dump["risk"]["drawdown_series"]


def test_contexts_register_only_derived_paths_present_in_the_current_evidence():
    context = ValidationRunContext(_completed_result())
    tools = ValidationInvestigatorTools(context)
    rolling = tools.calculate_rolling_performance(context.experiment_id, 21)
    drawdowns = tools.calculate_drawdown_episodes(context.experiment_id, top_n=2)
    comparisons = tools.compare_parameter_variants(context.experiment_id)

    performance = build_performance_context(context.result)
    risk = build_risk_context(context.result)
    robustness = build_robustness_context(context.result)

    assert rolling.evidence_ref in performance.allowed_evidence_refs
    assert drawdowns.evidence_ref in risk.allowed_evidence_refs
    assert comparisons.evidence_ref in robustness.allowed_evidence_refs
    assert "performance.rolling.window_63" not in performance.allowed_evidence_refs
    assert "risk.drawdown_episodes.top_5" not in risk.allowed_evidence_refs
    assert (
        "robustness.parameter_comparison.sharpe_ratio"
        not in robustness.allowed_evidence_refs
    )
    assert performance.performance.rolling_analyses[0].evidence_path == (
        rolling.evidence_ref
    )
    assert risk.risk.drawdown_analyses[0].evidence_path == drawdowns.evidence_ref
    assert robustness.robustness.parameter_comparisons[0].evidence_path == (
        comparisons.evidence_ref
    )


def test_evidence_reference_validation_is_role_and_experiment_bound():
    result = _completed_result()

    assert "performance.metrics.total_return_pct" in CORE_EVIDENCE_PATHS
    assert (
        validate_evidence_reference(
            "performance.metrics.total_return_pct",
            result,
            investigator="performance",
        )
        == "performance.metrics.total_return_pct"
    )
    assert "risk.metrics.max_drawdown_pct" not in allowed_evidence_references(
        result, investigator="performance"
    )

    with pytest.raises(EvidenceReferenceValidationError, match="not allowed"):
        validate_evidence_reference(
            "performance.metrics.not_a_metric",
            result,
            investigator="performance",
        )
    with pytest.raises(EvidenceReferenceValidationError, match="not allowed"):
        validate_evidence_reference(
            "risk.metrics.max_drawdown_pct",
            result,
            investigator="performance",
        )
    with pytest.raises(EvidenceReferenceValidationError, match="experiment_id"):
        validate_evidence_reference(
            "performance.metrics.total_return_pct",
            result,
            investigator="performance",
            experiment_id="another-experiment",
        )


def test_report_validation_checks_schema_importance_and_registered_references():
    context = ValidationRunContext(_completed_result())
    rolling = ValidationInvestigatorTools(context).calculate_rolling_performance(
        context.experiment_id, 21
    )
    valid = {
        "investigator": "performance",
        "conclusions": [
            {
                "conclusion_id": "performance_01",
                "text": "The tested strategy exceeded its benchmark.",
                "importance": "primary",
                "evidence_refs": [
                    "performance.metrics.excess_return_pct",
                    "performance.cumulative_returns",
                ],
            },
            {
                "conclusion_id": "performance_02",
                "text": "Rolling results show the return range across completed windows.",
                "importance": "supporting",
                "evidence_refs": [rolling.evidence_ref],
            },
        ],
    }

    parsed = validate_investigator_report(
        valid, context.result, experiment_id=context.experiment_id
    )
    assert isinstance(parsed, InvestigatorReport)

    invalid_reference = {
        **valid,
        "conclusions": [
            *valid["conclusions"][:1],
            {
                **valid["conclusions"][1],
                "evidence_refs": ["performance.rolling.window_63"],
            },
        ],
    }
    with pytest.raises(EvidenceReferenceValidationError, match="not allowed"):
        validate_investigator_report(invalid_reference, context.result)

    multiple_primary = {
        **valid,
        "conclusions": [
            *valid["conclusions"][:1],
            {**valid["conclusions"][1], "importance": "primary"},
        ],
    }
    with pytest.raises(ValueError, match="at most one primary"):
        validate_investigator_report(multiple_primary, context.result)


def test_tool_reference_rejects_a_cross_experiment_identifier():
    context = ValidationRunContext(_completed_result())
    tool_result = ValidationInvestigatorTools(context).calculate_tail_metrics(
        context.experiment_id
    )
    mismatched = tool_result.model_copy(update={"experiment_id": "another-experiment"})

    with pytest.raises(EvidenceReferenceValidationError, match="experiment_id"):
        validate_tool_evidence_result(
            mismatched,
            context.result,
            investigator="risk",
        )
