"""Lazy public surface for typed Research workflow components.

The runtime job models import ``research.models`` while direct-agent helpers
import the runtime trace model. Keeping this package surface lazy prevents
that legitimate pair of imports from eagerly creating an agents-to-research
cycle during process startup.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any


_EXPORTS: dict[str, tuple[str, str]] = {
    # Immutable contracts.
    "AnalystOutput": ("models", "AnalystOutput"),
    "ADAPTIVE_RESEARCH_POLICY": ("models", "ADAPTIVE_RESEARCH_POLICY"),
    "ArtifactStatus": ("models", "ArtifactStatus"),
    "CandidateThesis": ("models", "CandidateThesis"),
    "CampaignOutcome": ("models", "CampaignOutcome"),
    "CampaignWindows": ("models", "CampaignWindows"),
    "DiscoveryCandidateResult": ("models", "DiscoveryCandidateResult"),
    "DiscoveryCandidateSpec": ("models", "DiscoveryCandidateSpec"),
    "DiscoveryExperimentSpec": ("models", "DiscoveryExperimentSpec"),
    "DiscoveryResult": ("models", "DiscoveryResult"),
    "DiscoveryRunSummary": ("models", "DiscoveryRunSummary"),
    "EvidenceFinding": ("models", "EvidenceFinding"),
    "CandidateValidationResult": ("models", "CandidateValidationResult"),
    "PreflightConfigurationReport": ("models", "PreflightConfigurationReport"),
    "PreflightFamilyReport": ("models", "PreflightFamilyReport"),
    "PreflightFamilyStatus": ("models", "PreflightFamilyStatus"),
    "PreflightOutcome": ("models", "PreflightOutcome"),
    "ResearchCampaignResult": ("models", "ResearchCampaignResult"),
    "ResearchCampaignPolicy": ("models", "ResearchCampaignPolicy"),
    "ResearchEvidence": ("models", "ResearchEvidence"),
    "ResearchJobRequest": ("models", "ResearchJobRequest"),
    "ResearchTeamInput": ("models", "ResearchTeamInput"),
    "SelectionDiagnostics": ("models", "SelectionDiagnostics"),
    "StrategyFamilySpec": ("models", "StrategyFamilySpec"),
    "StrategyFamilyArtifactRecord": ("models", "StrategyFamilyArtifactRecord"),
    "StrategyParameterSet": ("models", "StrategyParameterSet"),
    "StrategyPreflightReport": ("models", "StrategyPreflightReport"),
    "StrategyResearchResult": ("models", "StrategyResearchResult"),
    "StrategySelection": ("models", "StrategySelection"),
    "SelectionMethod": ("models", "SelectionMethod"),
    "StrategySelectorCandidateContext": (
        "models",
        "StrategySelectorCandidateContext",
    ),
    "StrategySelectorContext": ("models", "StrategySelectorContext"),
    "ThesisResearchResult": ("models", "ThesisResearchResult"),
    "ThesisArtifactRecord": ("models", "ThesisArtifactRecord"),
    "ThesisStrategyRecord": ("models", "ThesisStrategyRecord"),
    "ValidationCandidate": ("models", "ValidationCandidate"),
    # Deterministic policy and execution.
    "build_campaign_windows": ("specification", "build_campaign_windows"),
    "build_discovery_subperiods": ("specification", "build_discovery_subperiods"),
    "freeze_strategy_family": ("specification", "freeze_strategy_family"),
    "validate_research_input": ("specification", "validate_research_input"),
    "extract_static_parameter_keys": ("preflight", "extract_static_parameter_keys"),
    "preflight_strategy_research": ("preflight", "preflight_strategy_research"),
    "preflight_strategy_result": ("preflight", "preflight_strategy_result"),
    "run_strategy_preflight": ("preflight", "run_strategy_preflight"),
    "synthetic_ohlcv_data": ("preflight", "synthetic_ohlcv_data"),
    "DiscoveryExperimentIdentityError": (
        "experiment",
        "DiscoveryExperimentIdentityError",
    ),
    "DiscoveryExperimentRunner": ("experiment", "DiscoveryExperimentRunner"),
    "DiscoveryExperimentSpecValidationError": (
        "experiment",
        "DiscoveryExperimentSpecValidationError",
    ),
    "DiscoveryMarketDataCoverageError": (
        "experiment",
        "DiscoveryMarketDataCoverageError",
    ),
    "run_discovery_experiment": ("experiment", "run_discovery_experiment"),
    "validate_discovery_experiment_spec": (
        "experiment",
        "validate_discovery_experiment_spec",
    ),
    # Direct agents and selection.
    "run_strategy_researcher": ("team", "run_strategy_researcher"),
    "run_thesis_researcher": ("team", "run_thesis_researcher"),
    "add_selection_diagnostics": ("selection", "add_selection_diagnostics"),
    "build_strategy_selector_context": (
        "selection",
        "build_strategy_selector_context",
    ),
    "build_validation_candidates": ("selection", "build_validation_candidates"),
    "run_strategy_selector": ("selection", "run_strategy_selector"),
    "validate_strategy_selection": ("selection", "validate_strategy_selection"),
    # Validation handoff and runtime orchestration.
    "run_validation_campaign": ("results", "run_validation_campaign"),
    "build_discovery_experiment_spec": (
        "workflow",
        "build_discovery_experiment_spec",
    ),
    "build_research_campaign_id": ("workflow", "build_research_campaign_id"),
    "run_research_campaign": ("workflow", "run_research_campaign"),
}


def __getattr__(name: str) -> Any:
    """Load a public component only when its owning module is requested."""
    try:
        module_name, attribute = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
    value = getattr(import_module(f"{__name__}.{module_name}"), attribute)
    globals()[name] = value
    return value


__all__ = list(_EXPORTS)
