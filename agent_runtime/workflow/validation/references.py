"""Canonical evidence-reference registration and investigator-report checks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from agent_runtime.workflow.validation.models import (
    InvestigatorReport,
    ToolEvidenceResult,
    ValidationEvidence,
    ValidationExperimentResult,
    ValidationVerdict,
)

InvestigatorDomain = Literal["performance", "risk", "robustness"]
EvidenceSource = ValidationEvidence | ValidationExperimentResult


class EvidenceReferenceValidationError(ValueError):
    """An evidence reference is invalid for the completed experiment in scope."""


# These are intentionally explicit rather than inferred from arbitrary nested
# model fields.  They form the public, reportable surface of core evidence and
# align with the fixed evidence-to-view mapping planned for Phase 6.
_SHARED_CORE_PATHS = frozenset(
    {
        "experiment.experiment_id",
        "experiment.hypothesis_id",
        "experiment.spec_hash",
        "experiment.universe",
        "experiment.benchmark",
        "experiment.test_start_date",
        "experiment.test_end_date",
        "experiment.data_hash",
        "experiment.baseline_run_id",
        "experiment.benchmark_run_id",
        "experiment.warnings",
        "experiment.limitations",
    }
)
_PERFORMANCE_CORE_PATHS = frozenset(
    {
        "performance.metrics.total_return_pct",
        "performance.metrics.benchmark_return_pct",
        "performance.metrics.excess_return_pct",
        "performance.metrics.cagr_pct",
        "performance.metrics.sharpe_ratio",
        "performance.metrics.win_rate_pct",
        "performance.metrics.profit_factor",
        "performance.metrics.number_of_trades",
        "performance.cumulative_returns",
    }
)
_RISK_CORE_PATHS = frozenset(
    {
        "risk.metrics.annualized_volatility_pct",
        "risk.metrics.max_drawdown_pct",
        "risk.metrics.sortino_ratio",
        "risk.metrics.downside_deviation_pct",
        "risk.metrics.worst_day_return_pct",
        "risk.drawdown_series",
    }
)
_ROBUSTNESS_CORE_PATHS = frozenset(
    {
        "robustness.variants",
        "robustness.subperiods",
        "robustness.baseline_liquidity_model",
        "robustness.execution_assumptions",
    }
)

CORE_EVIDENCE_PATHS = frozenset(
    _SHARED_CORE_PATHS
    | _PERFORMANCE_CORE_PATHS
    | _RISK_CORE_PATHS
    | _ROBUSTNESS_CORE_PATHS
)


def resolve_completed_evidence(
    source: EvidenceSource,
    *,
    experiment_id: str | None = None,
) -> ValidationEvidence:
    """Return evidence only when it belongs to one completed experiment.

    ``experiment_id`` is optional for ordinary report validation, but callers
    that carry an identifier from a tool or orchestration state can use it to
    reject a cross-experiment handoff before examining any path.
    """

    if isinstance(source, ValidationExperimentResult):
        if source.status != "completed" or source.evidence is None:
            raise EvidenceReferenceValidationError(
                "evidence references require a completed validation experiment"
            )
        evidence = source.evidence
        if evidence.experiment.experiment_id != source.experiment_id:
            raise EvidenceReferenceValidationError(
                "evidence experiment_id does not match the validation result"
            )
        if evidence.experiment.spec_hash != source.spec_hash:
            raise EvidenceReferenceValidationError(
                "evidence spec_hash does not match the validation result"
            )
    elif isinstance(source, ValidationEvidence):
        evidence = source
    else:
        raise TypeError(
            "source must be ValidationEvidence or ValidationExperimentResult"
        )

    if experiment_id is not None and evidence.experiment.experiment_id != experiment_id:
        raise EvidenceReferenceValidationError(
            "evidence reference experiment_id does not match the completed experiment"
        )
    return evidence


def allowed_evidence_references(
    source: EvidenceSource,
    *,
    investigator: InvestigatorDomain | None = None,
    experiment_id: str | None = None,
) -> frozenset[str]:
    """Return the exact reportable paths currently present in one experiment."""

    evidence = resolve_completed_evidence(source, experiment_id=experiment_id)
    paths = _SHARED_CORE_PATHS | _core_paths_for_investigator(investigator)
    if investigator in (None, "performance"):
        paths |= _performance_derived_paths(evidence)
    if investigator in (None, "risk"):
        paths |= _risk_derived_paths(evidence)
    if investigator in (None, "robustness"):
        paths |= _robustness_derived_paths(evidence)
    return frozenset(paths)


def validate_evidence_reference(
    reference: str,
    source: EvidenceSource,
    *,
    investigator: InvestigatorDomain | None = None,
    experiment_id: str | None = None,
) -> str:
    """Validate one canonical core or registered-derived evidence path."""

    if not isinstance(reference, str) or not reference.strip():
        raise EvidenceReferenceValidationError("evidence reference must be non-empty")
    if reference != reference.strip():
        raise EvidenceReferenceValidationError(
            "evidence references cannot have leading or trailing whitespace"
        )
    allowed = allowed_evidence_references(
        source,
        investigator=investigator,
        experiment_id=experiment_id,
    )
    if reference not in allowed:
        raise EvidenceReferenceValidationError(
            f"evidence reference is not allowed for this experiment: {reference}"
        )
    return reference


def validate_tool_evidence_result(
    tool_result: ToolEvidenceResult,
    source: EvidenceSource,
    *,
    investigator: InvestigatorDomain,
) -> ToolEvidenceResult:
    """Validate a compact tool response against the experiment it claims to use."""

    validate_evidence_reference(
        tool_result.evidence_ref,
        source,
        investigator=investigator,
        experiment_id=tool_result.experiment_id,
    )
    return tool_result


def validate_investigator_report(
    report: InvestigatorReport | Mapping[str, object],
    source: EvidenceSource,
    *,
    experiment_id: str | None = None,
) -> InvestigatorReport:
    """Validate a typed investigator report against its permitted evidence.

    Parsing through ``InvestigatorReport`` retains schema checks for conclusion
    count and unique conclusion IDs. This helper adds the result-dependent
    checks that a frozen Pydantic response model cannot perform by itself.
    """

    parsed = InvestigatorReport.model_validate(report)

    for conclusion in parsed.conclusions:
        for reference in conclusion.evidence_refs:
            validate_evidence_reference(
                reference,
                source,
                investigator=parsed.investigator,
                experiment_id=experiment_id,
            )
    return parsed


def validate_validation_verdict(
    verdict: ValidationVerdict | Mapping[str, object],
    source: EvidenceSource,
    reports: tuple[InvestigatorReport, ...],
    *,
    experiment_id: str | None = None,
) -> ValidationVerdict:
    """Validate that a verdict cites only returned conclusions and evidence.

    Verdict wording remains an orchestrator responsibility, but its identifiers
    are constrained here so it cannot promote an unreported claim or reach
    across experiments.  The empty-reference form is reserved for an
    ``INSUFFICIENT_EVIDENCE`` verdict emitted before investigators run.
    """

    parsed = ValidationVerdict.model_validate(verdict)
    conclusion_ids = [
        conclusion.conclusion_id
        for report in reports
        for conclusion in report.conclusions
    ]
    if len(conclusion_ids) != len(set(conclusion_ids)):
        raise EvidenceReferenceValidationError(
            "investigator conclusion IDs must be unique across the validation review"
        )
    unknown_conclusions = set(parsed.conclusion_refs) - set(conclusion_ids)
    if unknown_conclusions:
        raise EvidenceReferenceValidationError(
            "verdict references conclusions that were not returned by an investigator: "
            + ", ".join(sorted(unknown_conclusions))
        )

    report_evidence_refs = {
        reference
        for report in reports
        for conclusion in report.conclusions
        for reference in conclusion.evidence_refs
    }
    unreported_evidence = set(parsed.evidence_refs) - report_evidence_refs
    if unreported_evidence:
        raise EvidenceReferenceValidationError(
            "verdict references evidence that no investigator conclusion cited: "
            + ", ".join(sorted(unreported_evidence))
        )

    for reference in parsed.evidence_refs:
        validate_evidence_reference(
            reference,
            source,
            experiment_id=experiment_id,
        )
    return parsed


def _core_paths_for_investigator(
    investigator: InvestigatorDomain | None,
) -> frozenset[str]:
    if investigator is None:
        return _PERFORMANCE_CORE_PATHS | _RISK_CORE_PATHS | _ROBUSTNESS_CORE_PATHS
    if investigator == "performance":
        return _PERFORMANCE_CORE_PATHS
    if investigator == "risk":
        return _RISK_CORE_PATHS
    if investigator == "robustness":
        return _ROBUSTNESS_CORE_PATHS
    raise ValueError(f"unknown investigator domain: {investigator}")


def _performance_derived_paths(evidence: ValidationEvidence) -> frozenset[str]:
    return frozenset(
        [
            *(
                f"performance.attribution.by_{analysis.dimension}"
                for analysis in evidence.performance.attribution_analyses
            ),
            *(
                f"performance.rolling.window_{analysis.window_days}"
                for analysis in evidence.performance.rolling_analyses
            ),
            *(
                f"performance.concentration.top_{analysis.top_n}"
                for analysis in evidence.performance.concentration_analyses
            ),
        ]
    )


def _risk_derived_paths(evidence: ValidationEvidence) -> frozenset[str]:
    return frozenset(
        [
            *(
                f"risk.drawdown_episodes.top_{analysis.top_n}"
                for analysis in evidence.risk.drawdown_analyses
            ),
            *(
                f"risk.tail.confidence_{int(analysis.confidence * 100)}"
                for analysis in evidence.risk.tail_analyses
            ),
            *(
                f"risk.worst_periods.window_{analysis.window_days}.top_{analysis.top_n}"
                for analysis in evidence.risk.worst_period_analyses
            ),
        ]
    )


def _robustness_derived_paths(evidence: ValidationEvidence) -> frozenset[str]:
    return frozenset(
        [
            *(
                f"robustness.parameter_comparison.{analysis.metric}"
                for analysis in evidence.robustness.parameter_comparisons
            ),
            *(
                f"robustness.subperiod_comparison.{analysis.metric}"
                for analysis in evidence.robustness.subperiod_comparisons
            ),
            *(
                f"robustness.execution_comparison.{analysis.metric}"
                for analysis in evidence.robustness.execution_comparisons
            ),
            *(
                "robustness.liquidity_costs.by_symbol"
                for analysis in evidence.robustness.liquidity_cost_analyses
            ),
        ]
    )
