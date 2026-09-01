"""Phase 5 tests for job-bound Validation Team orchestration."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from copy import deepcopy
from datetime import date

import pytest
from google.antigravity import Agent
from google.antigravity.connections.local.local_connection import callable_to_tool_proto
from google.antigravity.tools.tool_runner import ToolRunner

from agent_runtime.backtest import InMemoryHistoricalDataProvider
from agent_runtime.tests.fixtures.validation import FROZEN_HYPOTHESIS
from agent_runtime.tests.test_validation_experiment import _bars, _spec
from agent_runtime.workflow import agents
from agent_runtime.workflow.agents import build_direct_agent_config
from agent_runtime.workflow.backends import antigravity_backend
from agent_runtime.workflow.backends.base import AgentConfigurationError
from agent_runtime.workflow.backends.openai_backend import _as_tool
from agent_runtime.workflow.validation import team as validation_team
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.models import (
    FrozenHypothesis,
    ParameterVariantSpec,
    ScalarParameter,
    ValidationVerdict,
)
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.team import (
    InvestigatorReviewError,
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
    context.execute_experiment(_spec(experiment_id="phase-5-synthetic"))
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
        "performance_investigator",
        "risk_investigator",
        "robustness_investigator",
    }
    assert all(spec.capabilities == frozenset() for spec in subagents.values())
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
            "compare_subperiods",
            "compare_execution_assumptions",
            "summarize_liquidity_costs",
        }


def test_research_variants_enable_only_the_robustness_comparison_tool():
    context = _completed_context()
    subagents = {spec.name: spec for spec in build_validation_subagents(context)}
    _, _, review_tools = validation_team._investigator_inputs(context, "robustness")

    assert context.has_parameter_variants
    assert {
        tool.__name__ for tool in subagents["performance_investigator"].custom_tools
    }.isdisjoint({"compare_parameter_variants"})
    assert {
        tool.__name__ for tool in subagents["risk_investigator"].custom_tools
    }.isdisjoint({"compare_parameter_variants"})
    assert {
        tool.__name__ for tool in subagents["robustness_investigator"].custom_tools
        } == {
            "compare_parameter_variants",
            "compare_subperiods",
            "compare_execution_assumptions",
            "summarize_liquidity_costs",
        }
    assert {tool.__name__ for tool in review_tools} == {
        "compare_parameter_variants",
        "compare_subperiods",
        "compare_execution_assumptions",
        "summarize_liquidity_costs",
    }

    comparison = context.compare_parameter_variants(context.experiment.experiment_id)
    assert comparison.evidence_ref == "robustness.parameter_comparison.total_return_pct"
    assert context.experiment.evidence.robustness.parameter_comparisons


def test_validation_investigator_tools_have_openai_descriptions():
    context = _completed_context()
    tool_sets = [
        validation_team._investigator_inputs(context, domain)[2]
        for domain in ("performance", "risk", "robustness")
    ]
    no_variant_robustness_tools = validation_team._robustness_tools(
        ValidationTeamContext()
    )

    described_tools = [
        _as_tool(tool)
        for tool_set in (*tool_sets, no_variant_robustness_tools)
        for tool in tool_set
    ]

    assert all(tool.description for tool in described_tools)
    assert {tool.name for tool in described_tools} >= {
        "calculate_attribution",
        "calculate_rolling_performance",
        "calculate_concentration",
        "calculate_drawdown_episodes",
        "calculate_tail_metrics",
        "calculate_worst_periods",
        "compare_parameter_variants",
        "compare_subperiods",
        "compare_execution_assumptions",
    }


def test_investigator_tools_are_rejected_before_experiment_completion():
    context = ValidationTeamContext()

    with pytest.raises(ValidationTeamStateError, match="completed validation"):
        context.calculate_rolling_performance("no-experiment")


async def test_validation_tools_survive_agent_config_deepcopy_and_share_context():
    context = _completed_context()
    _, instructions, performance_tools = validation_team._investigator_inputs(
        context, "performance"
    )
    performance_spec = build_direct_agent_config(
        instructions,
        custom_tools=performance_tools,
    )
    performance_config = antigravity_backend.build_direct_config(performance_spec)

    copied_performance_config = deepcopy(performance_config)
    Agent(performance_config)
    performance_schema = json.loads(
        callable_to_tool_proto(performance_config.tools[0]).parameters_json_schema
    )
    assert performance_schema["properties"]["experiment_id"]["type"] == "string"
    assert "$defs" not in performance_schema["properties"]
    attribution = await ToolRunner(copied_performance_config.tools).execute(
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


async def test_investigator_tool_traces_use_their_specialist_actor(monkeypatch):
    context = _completed_context()
    posted: list[dict] = []

    class _Response:
        status_code = 204

    class _Client:
        async def post(self, _url, *, content, headers):
            del headers
            posted.append(json.loads(content))
            return _Response()

    async def _fake_run_agent(config, prompt):
        del prompt
        tool_names = {tool.__name__ for tool in config.tools}
        if "calculate_attribution" in tool_names:
            domain, tool_name = "performance", "calculate_attribution"
        elif "calculate_tail_metrics" in tool_names:
            domain, tool_name = "risk", "calculate_tail_metrics"
        else:
            domain, tool_name = "robustness", "compare_subperiods"
        await validation_team.trace_client.emit(
            validation_team.TraceEvent(kind="tool_call", name=tool_name)
        )
        return json.dumps(_report(domain))

    monkeypatch.setattr(validation_team.trace_client, "_COLLECTOR", "http://runtime")
    monkeypatch.setattr(validation_team.trace_client, "_JOB_ID", "job-1")
    monkeypatch.setattr(validation_team.trace_client, "_client", _Client())
    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)

    await run_investigator_reviews(context)

    tool_actors = {
        event["name"]: event["actor"]
        for event in posted
        if event["kind"] == "tool_call"
    }
    assert tool_actors == {
        "calculate_attribution": "performance_investigator",
        "calculate_tail_metrics": "risk_investigator",
        "compare_subperiods": "robustness_investigator",
    }


async def test_investigator_artifact_compiles_tool_generated_evidence(monkeypatch):
    context = _completed_context()
    artifacts: list[dict[str, object]] = []

    async def _fake_run_agent(config, prompt):
        del config, prompt
        context.calculate_attribution(context.experiment.experiment_id)
        payload = _report("performance")
        payload["conclusions"][1]["evidence_refs"] = [  # type: ignore[index]
            "performance.attribution.by_symbol"
        ]
        return json.dumps(payload)

    async def _capture_artifact(name, payload, *, artifact_kind, actor):
        del name, artifact_kind, actor
        artifacts.append(payload)

    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)
    monkeypatch.setattr(
        validation_team.trace_client,
        "emit_artifact",
        _capture_artifact,
    )

    report = await validation_team._run_investigator_review(context, "performance")

    assert report.conclusions[1].evidence_refs == (
        "performance.attribution.by_symbol",
    )
    assert "performance.attribution.by_symbol" in {
        view["evidence_ref"] for view in artifacts[0]["views"]  # type: ignore[index]
    }


async def test_investigator_fallback_rebuilds_context_without_tools(monkeypatch):
    context = _completed_context()
    emitted = []
    calls: list[tuple[int, str]] = []

    async def _capture(event):
        emitted.append(event)

    async def _fake_run_agent(config, prompt):
        calls.append((len(config.tools), prompt))
        if config.tools:
            context.calculate_attribution(context.experiment.experiment_id)
            return "not json"
        assert "performance.attribution.symbol" in prompt
        assert "No tools are available on this fallback attempt" in prompt
        return json.dumps(_report("performance"))

    monkeypatch.setattr(validation_team.trace_client, "emit", _capture)
    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)

    report = await validation_team._run_investigator_review(context, "performance")

    assert [tool_count for tool_count, _ in calls] == [3, 3, 0]
    assert report.limitations[-1] == validation_team._TOOL_FREE_FALLBACK_LIMITATION
    stages = [(event.name, event.text) for event in emitted]
    assert (
        "performance_investigator_fallback",
        "started; mode=tool_free; reason=AgentResponseValidationError",
    ) in stages
    assert (
        "performance_investigator_fallback",
        "completed; mode=tool_free",
    ) in stages
    assert (
        "performance_investigator",
        "completed; mode=tool_free_fallback",
    ) in stages


async def test_investigator_configuration_failure_uses_tool_free_fallback(
    monkeypatch,
):
    context = _completed_context()
    tool_counts: list[int] = []

    async def _fake_run_agent(config, prompt):
        tool_counts.append(len(config.tools))
        if config.tools:
            raise AgentConfigurationError("calculate_attribution", TypeError("schema"))
        assert "No tools are available on this fallback attempt" in prompt
        return json.dumps(_report("performance"))

    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)

    report = await validation_team._run_investigator_review(context, "performance")

    assert tool_counts == [3, 0]
    assert report.limitations[-1] == validation_team._TOOL_FREE_FALLBACK_LIMITATION


async def test_investigator_fallback_failure_emits_both_failed_stages(monkeypatch):
    context = _completed_context()
    emitted = []
    calls = 0

    async def _capture(event):
        emitted.append(event)

    async def _fake_run_agent(config, prompt):
        nonlocal calls
        del config, prompt
        calls += 1
        return "not json"

    monkeypatch.setattr(validation_team.trace_client, "emit", _capture)
    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)

    with pytest.raises(InvestigatorReviewError, match="performance investigator"):
        await validation_team._run_investigator_review(context, "performance")

    assert calls == 3
    stages = [(event.name, event.text) for event in emitted]
    assert (
        "performance_investigator_fallback",
        "failed; error=AgentResponseValidationError",
    ) in stages
    assert (
        "performance_investigator",
        "failed; error=AgentResponseValidationError",
    ) in stages


async def test_incomplete_experiment_skips_all_investigators(monkeypatch):
    context = ValidationTeamContext(
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider([])
        )
    )
    context.execute_experiment(_spec(experiment_id="phase-5-insufficient"))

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


async def test_validation_pipeline_freezes_research_variants_before_acquisition():
    variants = (
        ParameterVariantSpec(
            variant_id="shorter_lookback",
            parameters={
                "lookback_trading_days": ScalarParameter(
                    value=63,
                    description="Shorter preregistered momentum lookback.",
                    unit="trading_days",
                ),
                "entry_percentile": FROZEN_HYPOTHESIS.parameters["entry_percentile"],
            },
            rationale="Research discovery's low parameter configuration.",
        ),
    )

    review = await validation_team.run_validation_pipeline(
        FROZEN_HYPOTHESIS,
        as_of_date=date(2025, 1, 1),
        parameter_variants=variants,
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider([])
        ),
    )

    assert review.experiment.status == "insufficient_evidence"
    assert review.experiment.frozen_spec.parameter_variants == variants
    assert (
        review.experiment.frozen_spec.baseline_parameters
        == FROZEN_HYPOTHESIS.parameters
    )
    assert (
        review.experiment.frozen_spec.strategy_code == FROZEN_HYPOTHESIS.strategy_code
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
        strategy_code=(
            "def generate_signals(data, parameters):\n    return data['close'].gt(0)\n"
        ),
        warmup_trading_days=2,
        max_positions=2,
        benchmark="SPY",
        supporting_evidence=("synthetic.trace.fixture",),
    )
    emitted = []

    async def fake_emit(event):
        emitted.append(event)

    def fake_specification_builder(received_hypothesis, as_of_date):
        assert received_hypothesis == hypothesis
        assert as_of_date == date(2025, 1, 1)
        return _spec(experiment_id="phase-8-trace")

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
    monkeypatch.setattr(
        validation_team,
        "build_standard_experiment_spec",
        fake_specification_builder,
    )
    monkeypatch.setattr(agents, "run_agent", fake_run_agent)

    review = await validation_team.run_validation_pipeline(
        hypothesis,
        as_of_date=date(2025, 1, 1),
        experiment_runner=ValidationExperimentRunner(
            provider=InMemoryHistoricalDataProvider(_bars())
        ),
    )

    assert review.experiment.status == "completed"
    stages = {
        (event.actor, event.name, event.text.split(";", 1)[0]) for event in emitted
    }
    assert {
        ("validation_orchestrator", "specification", "started"),
        ("validation_orchestrator", "specification", "completed"),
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
    artifacts = [
        json.loads(event.text) for event in emitted if event.kind == "artifact"
    ]
    assert {item["kind"] for item in artifacts} == {
        "validation_experiment",
        "investigator_report",
        "validation_verdict",
    }
    assert all(item["schema_version"] == "1" for item in artifacts)
    terminal_report = compile_validation_report(review)
    terminal_charts = [view.model_dump(mode="json") for view in terminal_report.chart_views]
    execution_payload = next(
        item["payload"] for item in artifacts if item["kind"] == "validation_experiment"
    )
    assert execution_payload["chart_views"] == terminal_charts
    for artifact in (item["payload"] for item in artifacts if item["kind"] == "investigator_report"):
        assert artifact["chart_views"] == [
            view for view in terminal_charts
            if view["evidence_ref"].startswith(f"{artifact['investigator']}.")
        ]
