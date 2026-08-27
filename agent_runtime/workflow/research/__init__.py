"""Typed contracts and deterministic policy for the Research workflow.

The package deliberately contains no agent or backtest execution code yet.
Those stages consume the immutable artifacts defined here in later phases.
"""

from agent_runtime.workflow.research.models import (
    AnalystOutput,
    CandidateThesis,
    CampaignOutcome,
    CampaignWindows,
    DiscoveryCandidateResult,
    DiscoveryCandidateSpec,
    DiscoveryExperimentSpec,
    DiscoveryResult,
    DiscoveryRunSummary,
    EvidenceFinding,
    FinalistValidationResult,
    ResearchCampaignResult,
    ResearchEvidence,
    ResearchJobRequest,
    ResearchTeamInput,
    SelectionDiagnostics,
    StrategyFamilySpec,
    StrategyParameterSet,
    StrategyResearchResult,
    StrategySelection,
    ThesisResearchResult,
    ValidationCandidate,
)
from agent_runtime.workflow.research.specification import (
    build_campaign_windows,
    build_discovery_subperiods,
    freeze_strategy_family,
    validate_research_input,
)

__all__ = [
    "AnalystOutput",
    "CandidateThesis",
    "CampaignOutcome",
    "CampaignWindows",
    "DiscoveryCandidateResult",
    "DiscoveryCandidateSpec",
    "DiscoveryExperimentSpec",
    "DiscoveryResult",
    "DiscoveryRunSummary",
    "EvidenceFinding",
    "FinalistValidationResult",
    "ResearchCampaignResult",
    "ResearchEvidence",
    "ResearchJobRequest",
    "ResearchTeamInput",
    "SelectionDiagnostics",
    "StrategyFamilySpec",
    "StrategyParameterSet",
    "StrategyResearchResult",
    "StrategySelection",
    "ThesisResearchResult",
    "ValidationCandidate",
    "build_campaign_windows",
    "build_discovery_subperiods",
    "freeze_strategy_family",
    "validate_research_input",
]
