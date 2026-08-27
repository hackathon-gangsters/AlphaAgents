"""Typed contracts and deterministic execution for the Validation Team.

Exports are resolved lazily.  The runtime's top-level job contracts import the
validation request and result types, while the validation team imports tracing
contracts from that same runtime module.  Avoiding eager agent imports here
keeps those two layers independent at module initialization time.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "CompiledEvidenceView": ("report", "CompiledEvidenceView"),
    "CompiledValidationReport": ("report", "CompiledValidationReport"),
    "ExperimentSpec": ("models", "ExperimentSpec"),
    "FrozenHypothesis": ("models", "FrozenHypothesis"),
    "InvestigatorReport": ("models", "InvestigatorReport"),
    "ReportCompilationError": ("report", "ReportCompilationError"),
    "ValidationExperimentResult": ("models", "ValidationExperimentResult"),
    "ValidationExperimentRunner": ("experiment", "ValidationExperimentRunner"),
    "ValidationInvestigatorTools": ("tools", "ValidationInvestigatorTools"),
    "ValidationPlanningError": ("team", "ValidationPlanningError"),
    "ValidationReviewResult": ("models", "ValidationReviewResult"),
    "ValidationRunContext": ("context", "ValidationRunContext"),
    "ValidationRunResult": ("results", "ValidationRunResult"),
    "ValidationTeamContext": ("team", "ValidationTeamContext"),
    "ValidationTeamStateError": ("team", "ValidationTeamStateError"),
    "ValidationVerdict": ("models", "ValidationVerdict"),
    "allowed_evidence_references": ("references", "allowed_evidence_references"),
    "build_performance_context": ("contexts", "build_performance_context"),
    "build_risk_context": ("contexts", "build_risk_context"),
    "build_robustness_context": ("contexts", "build_robustness_context"),
    "build_validation_subagents": ("team", "build_validation_subagents"),
    "compile_validation_report": ("report", "compile_validation_report"),
    "review_validation_experiment": ("team", "review_validation_experiment"),
    "run_experiment_planner": ("team", "run_experiment_planner"),
    "run_investigator_reviews": ("team", "run_investigator_reviews"),
    "run_validation_experiment": ("experiment", "run_validation_experiment"),
    "run_validation_pipeline": ("team", "run_validation_pipeline"),
    "resolve_evidence_reference": ("report", "resolve_evidence_reference"),
    "synthesize_validation_verdict": ("team", "synthesize_validation_verdict"),
    "validate_experiment_spec": ("experiment", "validate_experiment_spec"),
    "validate_investigator_report": ("references", "validate_investigator_report"),
    "validate_validation_verdict": ("references", "validate_validation_verdict"),
    "view_type_for_evidence_reference": ("report", "view_type_for_evidence_reference"),
}


def __getattr__(name: str) -> Any:
    """Load public validation symbols only when their dependency is needed."""
    try:
        module_name, attribute_name = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
    module = import_module(f"{__name__}.{module_name}")
    value = getattr(module, attribute_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted((*globals(), *_EXPORTS))


__all__ = list(_EXPORTS)
