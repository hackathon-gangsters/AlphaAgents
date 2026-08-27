"""Canonical typed Research fixtures for runtime transport tests."""

from __future__ import annotations

from datetime import date

from agent_runtime.workflow.research.models import (
    AnalystOutput,
    CampaignOutcome,
    EvidenceFinding,
    ResearchCampaignResult,
    ResearchEvidence,
    ResearchJobRequest,
    ResearchTeamInput,
)
from agent_runtime.workflow.research.specification import build_campaign_windows


AS_OF_DATE = date(2026, 1, 1)


def research_input() -> ResearchTeamInput:
    """Return the smallest input that satisfies the direct Research contract."""
    return ResearchTeamInput(
        research_question="Does intermediate-horizon momentum remain testable?",
        analyst_reports=(
            AnalystOutput(
                analyst="market",
                findings=(
                    EvidenceFinding(
                        evidence_id="momentum-study",
                        claim="A historical momentum spread was observed.",
                    ),
                ),
                limitations=("The observation is historical evidence only.",),
            ),
        ),
        evidence=(
            ResearchEvidence(
                evidence_id="momentum-study",
                observation_end_date=date(2021, 12, 31),
                data={"period": "2014-2021", "spread_return_pct": 8.2},
            ),
        ),
    )


def research_request() -> ResearchJobRequest:
    return ResearchJobRequest(research_input=research_input(), as_of_date=AS_OF_DATE)


def insufficient_campaign() -> ResearchCampaignResult:
    """Return a compact terminal result that needs no agent or market access."""
    return ResearchCampaignResult(
        outcome=CampaignOutcome.INSUFFICIENT_RESEARCH_EVIDENCE,
        campaign_id="research-runtime-fixture",
        windows=build_campaign_windows(AS_OF_DATE),
        limitations=("The fixture intentionally stops before strategy design.",),
    )
