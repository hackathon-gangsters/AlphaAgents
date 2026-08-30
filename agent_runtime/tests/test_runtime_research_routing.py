"""Stage 8 Research workflow routing and trace coverage."""

from __future__ import annotations

from datetime import date

import pytest

from agent_runtime.models import JobResultEnvelope, JobSpec
from agent_runtime.tests.fixtures.research import insufficient_campaign, research_request
from agent_runtime.workflow import base
from agent_runtime.workflow.analyst.schema import (
    AnalystReport,
    AnalystTeamBundle,
    EvidenceFinding as AnalystEvidenceFinding,
    EvidenceRecord,
)
from agent_runtime.workflow.research import workflow as research_workflow
from agent_runtime.workflow.research.models import (
    CandidateThesis,
    StrategyResearchResult,
    ThesisResearchResult,
)


def test_run_workflow_routes_typed_research_request(monkeypatch):
    expected = insufficient_campaign()
    seen: dict[str, object] = {}

    async def fake_campaign(request):
        seen["request"] = request
        return expected

    monkeypatch.setattr(base, "run_research_campaign", fake_campaign)
    monkeypatch.setattr(
        base,
        "run_analysis_team",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("wrong route")),
    )

    request = research_request()
    result = base.run_workflow(
        JobSpec(
            session_id="research-routing",
            message="this text must not become research input",
            workflow_kind="research",
            research_request=request,
        ),
        skills=["unused"],
        secrets={},
    )

    assert seen["request"] == request
    assert result == JobResultEnvelope(kind="research_campaign", payload=expected)
    assert result.schema_version == "1"


def test_full_workflow_adapts_analyst_claims_and_disables_only_its_cutoff(monkeypatch):
    from agent_runtime.tests.test_research_campaign import _completed_campaign_result

    bundle = AnalystTeamBundle(
        research_question="Test two momentum variants.",
        analyst_reports=[
            AnalystReport(
                analyst="market",
                findings=[
                    AnalystEvidenceFinding(
                        evidence_id="market_01",
                        claim="Momentum was positive in the supplied study.",
                    ),
                    AnalystEvidenceFinding(
                        evidence_id="market_02",
                        claim="Trend confirmation reduced drawdown in the supplied study.",
                    ),
                ],
            )
        ],
        evidence=[
            EvidenceRecord(evidence_id="market_01", data={"claim": "first"}),
            EvidenceRecord(evidence_id="market_02", data={"claim": "second"}),
        ],
    )
    expected = _completed_campaign_result()
    seen: dict[str, object] = {}
    emitted = []

    async def fake_analysis(message, history, skills):
        seen["analyst_args"] = (message, history, skills)
        return bundle

    async def fake_campaign(request, *, enforce_evidence_cutoff=True):
        seen["request"] = request
        seen["enforce_evidence_cutoff"] = enforce_evidence_cutoff
        return expected

    async def fake_emit(event):
        emitted.append(event)

    monkeypatch.setattr(base, "run_analysis_team", fake_analysis)
    monkeypatch.setattr(base, "run_research_campaign", fake_campaign)
    monkeypatch.setattr(base.trace_client, "emit", fake_emit)

    result = base.run_workflow(
        JobSpec(
            session_id="full-routing",
            message=bundle.research_question,
            workflow_kind="full",
        ),
        skills=["unused"],
        secrets={},
    )

    request = seen["request"]
    assert request.research_input.research_question == bundle.research_question
    assert [report.analyst for report in request.research_input.analyst_reports] == ["market"]
    assert [item.data for item in request.research_input.evidence] == [
        {"claim": "first"},
        {"claim": "second"},
    ]
    assert all(item.observation_end_date == date.today() for item in request.research_input.evidence)
    assert seen["enforce_evidence_cutoff"] is False
    assert result == JobResultEnvelope(kind="research_campaign", payload=expected)
    assert len(result.payload.candidate_validations) > 0
    assert [(event.name, event.text.split(";", 1)[0]) for event in emitted] == [
        ("analyst_handoff", "started"),
        ("analyst_handoff", "completed"),
    ]


def test_full_workflow_can_finish_with_insufficient_analyst_evidence(monkeypatch):
    bundle = AnalystTeamBundle(
        research_question="Test an unavailable source.",
        analyst_reports=[AnalystReport(analyst="market", limitations=["No data."])],
        evidence=[],
    )

    async def fake_analysis(*args, **kwargs):
        del args, kwargs
        return bundle

    async def fake_campaign(request, *, enforce_evidence_cutoff=True):
        assert request.research_input.evidence == ()
        assert enforce_evidence_cutoff is False
        return insufficient_campaign()

    monkeypatch.setattr(base, "run_analysis_team", fake_analysis)
    monkeypatch.setattr(base, "run_research_campaign", fake_campaign)

    result = base.run_workflow(
        JobSpec(
            session_id="full-insufficient",
            message=bundle.research_question,
            workflow_kind="full",
        ),
        skills=[],
        secrets={},
    )

    assert result.kind == "research_campaign"
    assert result.payload.outcome.value == "INSUFFICIENT_RESEARCH_EVIDENCE"
    assert result.payload.candidate_validations == ()


async def test_research_campaign_stops_before_strategy_generation_on_insufficient_theses(
    monkeypatch,
):
    emitted = []

    async def insufficient_theses(_research_input):
        return ThesisResearchResult(
            status="INSUFFICIENT_EVIDENCE",
            limitations=("The input does not support two independent theses.",),
        )

    async def should_not_run(*args, **kwargs):
        del args, kwargs
        raise AssertionError("strategy generation must not follow insufficient theses")

    async def fake_emit(event):
        emitted.append(event)

    monkeypatch.setattr(research_workflow.trace_client, "emit", fake_emit)
    campaign = await research_workflow.run_research_campaign(
        research_request(),
        thesis_researcher=insufficient_theses,
        strategy_researcher=should_not_run,
    )

    assert campaign == insufficient_campaign().model_copy(
        update={
            "campaign_id": research_workflow.build_research_campaign_id(
                research_request()
            ),
            "limitations": (
                "The input does not support two independent theses.",
                "Thesis research returned insufficient evidence.",
            ),
        }
    )
    assert [(event.name, event.text) for event in emitted] == [
        ("final_gate", "started"),
        ("final_gate", "completed; INSUFFICIENT_RESEARCH_EVIDENCE"),
    ]


def _thesis(thesis_id: str) -> CandidateThesis:
    return CandidateThesis(
        thesis_id=thesis_id,
        claim=f"{thesis_id} remains a falsifiable OHLCV hypothesis.",
        mechanism="A documented behavioral mechanism can be tested with daily prices.",
        rationale="The supplied evidence motivates a bounded executable test.",
        supporting_evidence=("momentum-study",),
        falsification_criteria=("The fixed baseline fails the discovery gates.",),
    )


@pytest.mark.parametrize("thesis_count", (1, 4))
async def test_adaptive_campaign_preserves_every_accepted_thesis_without_fillers(
    thesis_count: int,
):
    theses = tuple(_thesis(f"thesis-{index}") for index in range(1, thesis_count + 1))
    strategy_calls: list[tuple[str, ...]] = []

    async def thesis_researcher(_research_input):
        return ThesisResearchResult(status="COMPLETED", theses=theses)

    async def strategy_researcher(_research_input, thesis_result, **kwargs):
        del kwargs
        strategy_calls.append(tuple(thesis.thesis_id for thesis in thesis_result.theses))
        return StrategyResearchResult()

    campaign = await research_workflow.run_research_campaign(
        research_request(),
        thesis_researcher=thesis_researcher,
        strategy_researcher=strategy_researcher,
    )

    assert campaign.outcome.value == "NO_EXECUTABLE_STRATEGIES"
    assert [record.thesis.thesis_id for record in campaign.thesis_records if record.thesis] == [
        thesis.thesis_id for thesis in theses
    ]
    assert strategy_calls == [(thesis.thesis_id,) for thesis in theses]
    assert len(campaign.strategy_records) == thesis_count
    assert all(record.status.value == "NO_EXECUTABLE_FAMILY" for record in campaign.strategy_records)
