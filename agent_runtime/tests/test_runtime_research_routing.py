"""Stage 8 Research workflow routing and trace coverage."""

from __future__ import annotations

from agent_runtime.models import JobResultEnvelope, JobSpec
from agent_runtime.tests.fixtures.research import insufficient_campaign, research_request
from agent_runtime.workflow import base
from agent_runtime.workflow.research import workflow as research_workflow
from agent_runtime.workflow.research.models import ThesisResearchResult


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
