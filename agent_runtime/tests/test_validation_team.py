"""Phase 5 tests for job-bound Validation Team orchestration."""

from __future__ import annotations

import asyncio
import json
from collections import Counter

import pytest

from agent_runtime.backtest import InMemoryHistoricalDataProvider
from agent_runtime.tests.test_validation_experiment import _bars, _spec
from agent_runtime.workflow import agents
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.models import (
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
                "conclusion_id": f"{domain}_primary",
                "text": f"Primary {domain} conclusion.",
                "importance": "primary",
                "evidence_refs": [references[0]],
            },
            {
                "conclusion_id": f"{domain}_supporting",
                "text": f"Supporting {domain} conclusion.",
                "importance": "supporting",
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
                        "performance_primary",
                        "risk_primary",
                        "robustness_primary",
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
