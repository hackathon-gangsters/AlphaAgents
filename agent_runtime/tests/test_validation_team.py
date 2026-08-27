"""Phase 5 tests for job-bound Validation Team orchestration."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from copy import deepcopy

import pytest
from google.antigravity import Agent
from google.antigravity.connections.local.local_connection import callable_to_tool_proto
from google.antigravity.tools.tool_runner import ToolRunner

from agent_runtime.backtest import InMemoryHistoricalDataProvider
from agent_runtime.tests.test_validation_experiment import _bars, _spec
from agent_runtime.workflow import agents
from agent_runtime.workflow.agents import build_direct_agent_config
from agent_runtime.workflow.validation import team as validation_team
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.models import (
    FrozenHypothesis,
    ScalarParameter,
    ValidationVerdict,
)
from agent_runtime.workflow.validation.team import (
    ValidationTeamContext,
    ValidationTeamStateError,
    build_validation_subagents,
    review_validation_experiment,
    run_investigator_reviews,
)


def _completed_context() -> ValidationTeamContext:
    context = ValidationTeamContext(
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider(_bars())
        )
    )
    context.run_validation_experiment(_spec(experiment_id="phase-5-synthetic"))
    return context


def _report(domain: str) -> dict[str, object]:
    references = {
        "performance": (
            "performance.metrics.excess_return_pct",
            "performance.cumulative_returns",
        ),
        "risk": (
            "risk.metrics.max_drawdown_pct",
            "risk.drawdown_series",
        ),
        "robustness": (
            "robustness.variants",
            "robustness.execution_assumptions",
        ),
    }[domain]
    return {
        "investigator": domain,
        "conclusions": [
            {
                "conclusion_id": f"{domain}_01",
                "text": f"{domain.capitalize()} conclusion one.",
                "evidence_refs": [references[0]],
            },
            {
                "conclusion_id": f"{domain}_02",
                "text": f"{domain.capitalize()} conclusion two.",
                "evidence_refs": [references[1]],
            },
        ],
    }


def test_validation_subagents_have_only_their_job_bound_capabilities():
    context = ValidationTeamContext()
    subagents = {spec.name: spec for spec in build_validation_subagents(context)}

    assert set(subagents) == {
        "experiment_planner",
        "performance_investigator",
        "risk_investigator",
        "robustness_investigator",
    }
    assert all(spec.tools == () for spec in subagents.values())
    assert [tool.__name__ for tool in subagents["experiment_planner"].custom_tools] == [
        "run_validation_experiment"
    ]
    assert {
        tool.__name__ for tool in subagents["performance_investigator"].custom_tools
    } == {
        "calculate_attribution",
        "calculate_rolling_performance",
        "calculate_concentration",
    }
    assert {tool.__name__ for tool in subagents["risk_investigator"].custom_tools} == {
        "calculate_drawdown_episodes",
        "calculate_tail_metrics",
        "calculate_worst_periods",
    }
    assert {
        tool.__name__ for tool in subagents["robustness_investigator"].custom_tools
    } == {
        "compare_parameter_variants",
        "compare_subperiods",
        "compare_execution_assumptions",
    }


def test_investigator_tools_are_rejected_before_planner_completion():
    context = ValidationTeamContext()

    with pytest.raises(ValidationTeamStateError, match="completed validation"):
        context.calculate_rolling_performance("no-experiment")


async def test_validation_tools_survive_agent_config_deepcopy_and_share_context():
    context = ValidationTeamContext(
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider(_bars())
        )
    )
    planner = build_validation_subagents(context)[0]
    planner_config = build_direct_agent_config(
        planner.instructions,
        custom_tools=planner.custom_tools,
    )

    copied_planner_config = deepcopy(planner_config)
    Agent(planner_config)
    planner_schema = json.loads(
        callable_to_tool_proto(planner.custom_tools[0]).parameters_json_schema
    )
    assert planner_schema["properties"]["spec"]["type"] == "object"
    assert "ParameterVariantSpec" in planner_schema["$defs"]
    assert "$defs" not in planner_schema["properties"]["spec"]
    planner_result = await ToolRunner(copied_planner_config.tools).execute(
        "run_validation_experiment",
        spec=_spec(experiment_id="copy-safe-planner").model_dump(mode="json"),
    )

    assert planner_result["status"] == "completed"
    assert context.has_experiment
    assert context.experiment.experiment_id == "copy-safe-planner"

    for domain in ("performance", "risk", "robustness"):
        _, instructions, custom_tools = validation_team._investigator_inputs(
            context, domain
        )
        Agent(build_direct_agent_config(instructions, custom_tools=custom_tools))

    _, _, performance_tools = validation_team._investigator_inputs(
        context, "performance"
    )
    attribution = await ToolRunner(list(performance_tools)).execute(
        "calculate_attribution",
        experiment_id=context.experiment.experiment_id,
    )

    assert attribution.analysis_id
    assert context.experiment.evidence.performance.attribution_analyses


async def test_investigator_reports_run_concurrently_and_retry_only_invalid_role(
    monkeypatch,
):
    context = _completed_context()
    calls: Counter[str] = Counter()
    started: set[str] = set()
    gate = asyncio.Event()

    async def fake_run_agent(config, prompt):
        del prompt
        tool_names = {tool.__name__ for tool in config.tools}
        if not tool_names:
            return json.dumps(
                {
                    "outcome": "MIXED",
                    "reasoning": "The investigator reports disagree.",
                    "conclusion_refs": [
                        "performance_01",
                        "risk_01",
                        "robustness_01",
                    ],
                    "evidence_refs": [
                        "performance.metrics.excess_return_pct",
                        "risk.metrics.max_drawdown_pct",
                        "robustness.variants",
                    ],
                }
            )
        domain = (
            "performance"
            if "calculate_attribution" in tool_names
            else "risk"
            if "calculate_tail_metrics" in tool_names
            else "robustness"
        )
        calls[domain] += 1
        started.add(domain)
        if len(started) == 3:
            gate.set()
        await asyncio.wait_for(gate.wait(), timeout=1)
        if domain == "risk" and calls[domain] == 1:
            invalid = _report(domain)
            invalid["conclusions"][0]["evidence_refs"] = [  # type: ignore[index]
                "performance.metrics.total_return_pct"
            ]
            return json.dumps(invalid)
        return json.dumps(_report(domain))

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)
    reports = await run_investigator_reviews(context)

    assert [report.investigator for report in reports] == [
        "performance",
        "risk",
        "robustness",
    ]
    assert started == {"performance", "risk", "robustness"}
    assert calls == {"performance": 1, "risk": 2, "robustness": 1}

    review = await review_validation_experiment(context)
    assert review.verdict.outcome == "MIXED"
    assert review.investigator_reports == reports


async def test_incomplete_experiment_skips_all_investigators(monkeypatch):
    context = ValidationTeamContext(
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider([])
        )
    )
    context.run_validation_experiment(_spec(experiment_id="phase-5-insufficient"))

    async def no_agent_call(*args, **kwargs):
        raise AssertionError("incomplete experiments must skip investigators")

    monkeypatch.setattr(agents, "run_agent", no_agent_call)
    review = await review_validation_experiment(context)

    assert review.experiment.status == "insufficient_evidence"
    assert review.investigator_reports == ()
    assert review.verdict == ValidationVerdict(
        outcome="INSUFFICIENT_EVIDENCE",
        reasoning="The experiment did not produce complete validation evidence.",
        limitations=(review.experiment.failure.message,),
    )


async def test_validation_pipeline_emits_all_required_workflow_stages(monkeypatch):
    hypothesis = FrozenHypothesis(
        hypothesis_id="synthetic-hypothesis",
        hypothesis_version=1,
        thesis="Synthetic hypothesis for trace coverage.",
        rationale="Exercises deterministic workflow stages.",
        universe=("AAA", "BBB"),
        signal_description="Synthetic buy-and-hold signal.",
        entry_rule="Enter on the first completed signal.",
        exit_rule="Exit at the end of the window.",
        parameters={
            "lookback": ScalarParameter(
                value=2,
                description="Synthetic parameter used by a variant.",
            )
        },
        benchmark="SPY",
        supporting_evidence=("synthetic.trace.fixture",),
    )
    emitted = []

    async def fake_emit(event):
        emitted.append(event)

    async def fake_planner(context, received_hypothesis):
        assert received_hypothesis == hypothesis
        context.run_validation_experiment(_spec(experiment_id="phase-8-trace"))
        return context.experiment

    async def fake_run_agent(config, prompt):
        del prompt
        tool_names = {tool.__name__ for tool in config.tools}
        if not tool_names:
            return json.dumps(
                {
                    "outcome": "MIXED",
                    "reasoning": "The three evidence domains are mixed.",
                    "conclusion_refs": [
                        "performance_01",
                        "risk_01",
                        "robustness_01",
                    ],
                    "evidence_refs": [
                        "performance.metrics.excess_return_pct",
                        "risk.metrics.max_drawdown_pct",
                        "robustness.variants",
                    ],
                }
            )
        domain = (
            "performance"
            if "calculate_attribution" in tool_names
            else "risk"
            if "calculate_tail_metrics" in tool_names
            else "robustness"
        )
        return json.dumps(_report(domain))

    monkeypatch.setattr(validation_team.trace_client, "emit", fake_emit)
    monkeypatch.setattr(validation_team, "run_experiment_planner", fake_planner)
    monkeypatch.setattr(agents, "run_agent", fake_run_agent)

    review = await validation_team.run_validation_pipeline(
        hypothesis,
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider(_bars())
        ),
    )

    assert review.experiment.status == "completed"
    stages = {
        (event.actor, event.name, event.text.split(";", 1)[0]) for event in emitted
    }
    assert {
        ("validation_orchestrator", "planning", "started"),
        ("validation_orchestrator", "planning", "completed"),
        ("validation_orchestrator", "acquisition", "completed"),
        ("validation_orchestrator", "execution", "completed"),
        ("performance_investigator", "performance_investigator", "started"),
        ("performance_investigator", "performance_investigator", "completed"),
        ("risk_investigator", "risk_investigator", "started"),
        ("risk_investigator", "risk_investigator", "completed"),
        ("robustness_investigator", "robustness_investigator", "started"),
        ("robustness_investigator", "robustness_investigator", "completed"),
        ("validation_orchestrator", "verdict", "started"),
        ("validation_orchestrator", "verdict", "completed"),
    }.issubset(stages)
    acquisition_event = next(event for event in emitted if event.name == "acquisition")
    assert review.experiment.data_snapshot.data_hash in acquisition_event.text
