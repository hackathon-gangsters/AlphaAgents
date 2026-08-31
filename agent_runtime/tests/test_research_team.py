"""Offline tests for the two direct, typed Research workflow agents."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest

from agent_runtime.workflow import agents
from agent_runtime.workflow.backends import ReasoningEffort
from agent_runtime.workflow.research import team as research_team
from agent_runtime.workflow.research.models import (
    AnalystOutput,
    CandidateThesis,
    EvidenceFinding,
    ResearchEvidence,
    ResearchTeamInput,
    StrategyFamilySpec,
    StrategyParameterSet,
    StrategyResearchResult,
    ThesisResearchResult,
)
from agent_runtime.workflow.research.prompts import STRATEGY_CODE_CONTRACT
from agent_runtime.workflow.validation.models import ScalarParameter

MOMENTUM_CODE = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["lookback"]).gt(0)
"""

VOLUME_CODE = """\
def generate_signals(data, parameters):
    return data["volume"].rolling(parameters["lookback"]).mean().gt(0)
"""


def _research_input() -> ResearchTeamInput:
    return ResearchTeamInput(
        research_question="Can intermediate momentum survive explicit costs?",
        analyst_reports=(
            AnalystOutput(
                analyst="market",
                findings=(
                    EvidenceFinding(
                        evidence_id="momentum-study",
                        claim="Momentum persisted in the measured market.",
                    ),
                ),
                limitations=("The study is not a live forecast.",),
            ),
            AnalystOutput(
                analyst="risk",
                findings=(
                    EvidenceFinding(
                        evidence_id="reversal-study",
                        claim="Momentum can reverse sharply in stressed markets.",
                    ),
                ),
                limitations=("The stress sample was limited.",),
            ),
        ),
        evidence=(
            ResearchEvidence(
                evidence_id="momentum-study",
                observation_end_date=date(2021, 12, 31),
                data={"result": "positive intermediate momentum"},
            ),
            ResearchEvidence(
                evidence_id="reversal-study",
                observation_end_date=date(2021, 12, 31),
                data={"result": "reversal risk in stressed markets"},
            ),
        ),
    )


def _thesis(thesis_id: str, supporting_evidence: str) -> CandidateThesis:
    return CandidateThesis(
        thesis_id=thesis_id,
        claim=f"{thesis_id} is testable with daily OHLCV data.",
        mechanism="Slow information diffusion can produce a persistent trend.",
        rationale="The supplied study motivates a bounded historical test.",
        supporting_evidence=(supporting_evidence,),
        conflicting_evidence=(
            ("reversal-study",) if supporting_evidence == "momentum-study" else ()
        ),
        falsification_criteria=("Cost-stressed returns do not remain positive.",),
    )


def _completed_theses() -> ThesisResearchResult:
    return ThesisResearchResult(
        status="COMPLETED",
        theses=(
            _thesis("momentum", "momentum-study"),
            _thesis("reversal-aware", "reversal-study"),
        ),
        limitations=("The evidence is historical and limited.",),
    )


def _family(
    family_id: str,
    thesis_id: str,
    strategy_code: str,
) -> StrategyFamilySpec:
    return StrategyFamilySpec(
        family_id=family_id,
        thesis_id=thesis_id,
        rationale="A compact, parameterized OHLCV implementation of the thesis.",
        universe=("AAPL", "MSFT"),
        benchmark="SPY",
        signal_description="A trailing OHLCV feature determines the long signal.",
        entry_rule="Enter at the next open when the signal is true.",
        exit_rule="Exit at the next open when the signal is false.",
        holding_period="Hold while the signal remains true.",
        strategy_code=strategy_code,
        warmup_trading_days=30,
        max_positions=2,
        parameter_sets=(
            StrategyParameterSet(
                parameter_set_id="low",
                parameters={
                    "lookback": ScalarParameter(
                        value=20,
                        description="Trailing window.",
                        unit="trading_days",
                    )
                },
                rationale="Short neighboring window.",
            ),
            StrategyParameterSet(
                parameter_set_id="base",
                parameters={
                    "lookback": ScalarParameter(
                        value=30,
                        description="Trailing window.",
                        unit="trading_days",
                    )
                },
                rationale="Evidence-motivated base window.",
            ),
            StrategyParameterSet(
                parameter_set_id="high",
                parameters={
                    "lookback": ScalarParameter(
                        value=40,
                        description="Trailing window.",
                        unit="trading_days",
                    )
                },
                rationale="Long neighboring window.",
            ),
        ),
        limitations=("Can lag during sharp reversals.",),
    )


def _strategies() -> StrategyResearchResult:
    return StrategyResearchResult(
        families=(
            _family("momentum-family", "momentum", MOMENTUM_CODE),
            _family("volume-family", "reversal-aware", VOLUME_CODE),
        )
    )


async def test_thesis_researcher_uses_a_direct_tool_free_typed_agent(monkeypatch):
    captured: dict[str, object] = {}

    async def fake_run(config, prompt, response_model, *, response_validator=None):
        captured.update(config=config, prompt=prompt, response_model=response_model)
        result = _completed_theses()
        return response_validator(result) if response_validator else result

    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_run)

    result = await research_team.run_thesis_researcher(_research_input())

    assert result == _completed_theses()
    config = captured["config"]
    assert config.custom_tools == ()
    assert config.response_model is ThesisResearchResult
    assert config.reasoning_effort is ReasoningEffort.LOW
    assert captured["response_model"] is ThesisResearchResult
    assert "Validated research input" in captured["prompt"]


async def test_thesis_researcher_has_a_stage_deadline(monkeypatch):
    async def never_finishes(*args, **kwargs):
        del args, kwargs
        await asyncio.Event().wait()

    stages: list[str] = []

    async def capture_stage(stage, status):
        del stage
        stages.append(status)

    monkeypatch.setattr(research_team, "run_agent_with_response_model", never_finishes)
    monkeypatch.setattr(research_team, "_emit_research_stage", capture_stage)
    monkeypatch.setattr(research_team, "DIRECT_AGENT_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(TimeoutError):
        await research_team.run_thesis_researcher(_research_input())

    assert stages == ["started", "failed"]


async def test_thesis_researcher_repairs_json_and_rejects_unknown_evidence(monkeypatch):
    invalid = _completed_theses().model_dump(mode="json")
    invalid["theses"][0]["supporting_evidence"] = ["not-in-input"]
    responses = iter([json.dumps(invalid), _completed_theses().model_dump_json()])
    prompts: list[str] = []

    async def fake_run_agent(config, prompt):
        del config
        prompts.append(prompt)
        return next(responses)

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)

    result = await research_team.run_thesis_researcher(_research_input())

    assert result.status == "COMPLETED"
    assert len(prompts) == 2
    assert "previous final response was invalid" in prompts[1]
    assert "not-in-input" in prompts[1]


async def test_thesis_researcher_allows_structured_insufficient_evidence(monkeypatch):
    async def fake_run(config, prompt, response_model, *, response_validator=None):
        del config, prompt, response_model
        result = ThesisResearchResult(
            status="INSUFFICIENT_EVIDENCE",
            limitations=("Only one claim has enough dated support.",),
        )
        return response_validator(result) if response_validator else result

    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_run)

    result = await research_team.run_thesis_researcher(_research_input())

    assert result.status == "INSUFFICIENT_EVIDENCE"
    assert result.theses == ()


async def test_strategy_researcher_limits_prompt_to_thesis_referenced_evidence(
    monkeypatch,
):
    captured: dict[str, object] = {}

    async def fake_run(config, prompt, response_model, *, response_validator=None):
        captured.update(config=config, prompt=prompt, response_model=response_model)
        result = _strategies()
        return response_validator(result) if response_validator else result

    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_run)

    result = await research_team.run_strategy_researcher(
        _research_input(), _completed_theses()
    )

    assert result == _strategies()
    assert captured["response_model"] is StrategyResearchResult
    assert "Completed theses" in captured["prompt"]
    assert "Evidence authorized by those theses" in captured["prompt"]
    config = captured["config"]
    assert config.custom_tools == ()
    assert config.response_model is StrategyResearchResult
    assert config.reasoning_effort is ReasoningEffort.LOW
    assert STRATEGY_CODE_CONTRACT in config.instructions
    assert "raw scalar value" in STRATEGY_CODE_CONTRACT
    assert 'Never use `parameters["lookback"]["value"]`' in STRATEGY_CODE_CONTRACT


async def test_strategy_researcher_has_a_stage_deadline(monkeypatch):
    async def never_finishes(*args, **kwargs):
        del args, kwargs
        await asyncio.Event().wait()

    stages: list[str] = []

    async def capture_stage(stage, status):
        del stage
        stages.append(status)

    monkeypatch.setattr(research_team, "run_agent_with_response_model", never_finishes)
    monkeypatch.setattr(research_team, "_emit_research_stage", capture_stage)
    monkeypatch.setattr(research_team, "DIRECT_AGENT_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(TimeoutError):
        await research_team.run_strategy_researcher(
            _research_input(), _completed_theses()
        )

    assert stages == ["started", "failed"]


async def test_strategy_researcher_repeats_execution_contract_during_preflight_repair(
    monkeypatch,
):
    captured: dict[str, object] = {}

    async def fake_run(config, prompt, response_model, *, response_validator=None):
        captured.update(config=config, prompt=prompt, response_model=response_model)
        result = _strategies()
        return response_validator(result) if response_validator else result

    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_run)
    errors = ("family 'momentum-family', base: dry-run failed",)

    result = await research_team.run_strategy_researcher(
        _research_input(),
        _completed_theses(),
        preflight_errors=errors,
        previous_result=_strategies(),
    )

    assert result == _strategies()
    assert captured["response_model"] is StrategyResearchResult
    assert STRATEGY_CODE_CONTRACT in captured["prompt"]
    assert "Previous complete strategy result" in captured["prompt"]
    assert "Deterministic preflight errors to repair" in captured["prompt"]
    assert errors[0] in captured["prompt"]
    assert "raw scalar value" in captured["prompt"]


async def test_strategy_researcher_rejects_unavailable_thesis_evidence_before_agent(
    monkeypatch,
):
    called = False

    async def fake_run(*args, **kwargs):
        nonlocal called
        del args, kwargs
        called = True
        raise AssertionError("the direct agent must not run")

    unavailable = ThesisResearchResult(
        status="COMPLETED",
        theses=(
            _thesis("momentum", "momentum-study"),
            _thesis("reversal-aware", "missing-evidence"),
        ),
    )
    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_run)

    with pytest.raises(ValueError, match="unavailable to strategy research"):
        await research_team.run_strategy_researcher(_research_input(), unavailable)
    assert called is False


async def test_strategy_researcher_repairs_incomplete_parameter_sets(monkeypatch):
    invalid = _strategies().model_dump(mode="json")
    invalid["families"][0]["parameter_sets"] = invalid["families"][0]["parameter_sets"][
        :-1
    ]
    responses = iter([json.dumps(invalid), _strategies().model_dump_json()])
    prompts: list[str] = []

    async def fake_run_agent(config, prompt):
        del config
        prompts.append(prompt)
        return next(responses)

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)

    result = await research_team.run_strategy_researcher(
        _research_input(), _completed_theses()
    )

    assert result == _strategies()
    assert len(prompts) == 2
    assert "previous final response was invalid" in prompts[1]
    assert "at least 3 items" in prompts[1]


async def test_strategy_researcher_repairs_duplicate_source_families(monkeypatch):
    duplicate = StrategyResearchResult(
        families=(
            _family("momentum-family", "momentum", MOMENTUM_CODE),
            _family("copy-family", "reversal-aware", MOMENTUM_CODE),
        )
    )
    responses = iter([duplicate.model_dump_json(), _strategies().model_dump_json()])

    async def fake_run_agent(config, prompt):
        del config, prompt
        return next(responses)

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)

    result = await research_team.run_strategy_researcher(
        _research_input(), _completed_theses()
    )

    assert result == _strategies()


async def test_direct_agent_lifecycle_is_traced_on_success_and_failure(monkeypatch):
    events = []

    async def fake_emit(event):
        events.append(event)

    async def fake_success(config, prompt, response_model, *, response_validator=None):
        del config, prompt, response_model
        result = _completed_theses()
        return response_validator(result) if response_validator else result

    monkeypatch.setattr(research_team.trace_client, "emit", fake_emit)
    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_success)

    await research_team.run_thesis_researcher(_research_input())
    assert [(event.kind, event.name) for event in events] == [
        ("workflow_stage", "thesis_researcher"),
        ("artifact", "thesis_researcher"),
        ("workflow_stage", "thesis_researcher"),
    ]
    artifact = json.loads(events[1].text)
    assert artifact["kind"] == "thesis_research_result"
    assert artifact["payload"]["theses"] == [
        item.model_dump(mode="json") for item in _completed_theses().theses
    ]

    async def fake_failure(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(research_team, "run_agent_with_response_model", fake_failure)
    with pytest.raises(RuntimeError, match="model unavailable"):
        await research_team.run_thesis_researcher(_research_input())
    assert [(event.name, event.text) for event in events[-2:]] == [
        ("thesis_researcher", "started"),
        ("thesis_researcher", "failed"),
    ]
