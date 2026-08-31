"""Offline coverage for deterministic Research strategy preflight."""

from __future__ import annotations

from datetime import date

import pytest

from agent_runtime.backtest.engine import BacktestEngine
from agent_runtime.workflow.research.models import (
    AnalystOutput,
    CandidateThesis,
    EvidenceFinding,
    PreflightFamilyStatus,
    PreflightOutcome,
    ResearchEvidence,
    ResearchTeamInput,
    StrategyFamilySpec,
    StrategyParameterSet,
    StrategyResearchResult,
    ThesisResearchResult,
)
from agent_runtime.workflow.research.preflight import (
    extract_static_parameter_keys,
    preflight_strategy_research,
    run_strategy_preflight,
)
from agent_runtime.workflow.validation.models import ScalarParameter


SAFE_CODE = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["lookback"]).gt(0)
"""

SECOND_SAFE_CODE = """\
def generate_signals(data, parameters):
    return data["volume"].rolling(parameters["lookback"]).mean().gt(0)
"""

WRAPPED_MOMENTUM_CODE = """\
def generate_signals(data, parameters):
    lookback = parameters["lookback"]["value"]
    return data["close"].pct_change(lookback).gt(0)
"""

WRAPPED_VOLUME_CODE = """\
def generate_signals(data, parameters):
    lookback = parameters['lookback']['value']
    return data["volume"].rolling(lookback).mean().gt(0)
"""

UNRELATED_VALUE_CODE = """\
def generate_signals(data, parameters):
    metadata = {"value": parameters["lookback"]}
    return data["close"].pct_change(metadata["value"]).gt(0)
"""

SYMBOL_MAPPING_CODE = """\
def generate_signals(data, parameters):
    lookback = parameters["lookback"]
    for ticker, frame in data.items():
        return frame.sort_values("date").shift(lookback)
"""

IMPORTING_CODE = """\
import pandas as pd

def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["lookback"]).gt(0)
"""


def _family(
    family_id: str,
    thesis_id: str,
    strategy_code: str = SAFE_CODE,
) -> StrategyFamilySpec:
    return StrategyFamilySpec(
        family_id=family_id,
        thesis_id=thesis_id,
        rationale="A compact, fixed OHLCV expression of the supplied thesis.",
        universe=("AAPL", "MSFT"),
        benchmark="SPY",
        signal_description="A trailing daily OHLCV feature controls the signal.",
        entry_rule="Enter at the next open after a positive signal.",
        exit_rule="Exit at the next open after a negative signal.",
        holding_period="Hold while the signal is positive.",
        strategy_code=strategy_code,
        warmup_trading_days=30,
        max_positions=2,
        parameter_sets=(
            StrategyParameterSet(
                parameter_set_id="low",
                parameters={
                    "lookback": ScalarParameter(
                        value=20,
                        description="Short trailing window.",
                        unit="trading_days",
                    )
                },
                rationale="Short neighboring setting.",
            ),
            StrategyParameterSet(
                parameter_set_id="base",
                parameters={
                    "lookback": ScalarParameter(
                        value=30,
                        description="Base trailing window.",
                        unit="trading_days",
                    )
                },
                rationale="Evidence-motivated setting.",
            ),
            StrategyParameterSet(
                parameter_set_id="high",
                parameters={
                    "lookback": ScalarParameter(
                        value=40,
                        description="Long trailing window.",
                        unit="trading_days",
                    )
                },
                rationale="Long neighboring setting.",
            ),
        ),
        limitations=("The signal can lag a rapid reversal.",),
    )


def _strategies(
    first_code: str = SAFE_CODE,
) -> StrategyResearchResult:
    return StrategyResearchResult(
        families=(
            _family("momentum", "thesis-momentum", first_code),
            _family("volume", "thesis-volume", SECOND_SAFE_CODE),
        )
    )


def _research_input() -> ResearchTeamInput:
    return ResearchTeamInput(
        research_question="Can two OHLCV hypotheses survive a deterministic test?",
        analyst_reports=(
            AnalystOutput(
                analyst="market",
                findings=(
                    EvidenceFinding(
                        evidence_id="study",
                        claim="The historical study supports a bounded test.",
                    ),
                ),
            ),
        ),
        evidence=(
            ResearchEvidence(
                evidence_id="study",
                observation_end_date=date(2021, 12, 31),
                data={"result": "testable historical relationship"},
            ),
        ),
    )


def _theses() -> ThesisResearchResult:
    thesis = CandidateThesis(
        thesis_id="thesis-momentum",
        claim="Momentum is a testable daily OHLCV hypothesis.",
        mechanism="Slow information diffusion can create trends.",
        rationale="The supplied study supports a bounded experiment.",
        supporting_evidence=("study",),
        falsification_criteria=("The test does not survive explicit costs.",),
    )
    return ThesisResearchResult(
        status="COMPLETED",
        theses=(thesis, thesis.model_copy(update={"thesis_id": "thesis-volume"})),
    )


def test_preflight_accepts_safe_families_and_freezes_hashes(monkeypatch):
    def fail_if_discovery_starts(*args, **kwargs):
        del args, kwargs
        raise AssertionError("preflight must not start a backtest")

    monkeypatch.setattr(BacktestEngine, "run_from_snapshot", fail_if_discovery_starts)

    report = preflight_strategy_research(_strategies())

    assert [family.status for family in report.families] == [
        PreflightFamilyStatus.ACCEPTED,
        PreflightFamilyStatus.ACCEPTED,
    ]
    assert report.repair_attempted is False
    assert [family.family_id for family in report.accepted_families] == [
        "momentum",
        "volume",
    ]
    assert all(family.family_hash for family in report.accepted_families)
    assert all(
        family.family_hash == family.canonical_hash()
        for family in report.accepted_families
    )
    assert [family.strategy_code for family in report.accepted_families] == [
        SAFE_CODE,
        SECOND_SAFE_CODE,
    ]
    assert all(
        not configuration.errors
        for family in report.families
        for configuration in family.configurations
    )


def test_preflight_canonicalizes_yahoo_symbols_before_freezing():
    family = _family("momentum", "thesis-momentum").model_copy(
        update={"universe": ("nvda",), "benchmark": "SPX", "max_positions": 1}
    )

    report = preflight_strategy_research(
        StrategyResearchResult(families=(family, _strategies().families[1]))
    )

    assert report.repair_attempted is False
    frozen = next(item for item in report.accepted_families if item.family_id == "momentum")
    assert frozen.universe == ("NVDA",)
    assert frozen.benchmark == "^GSPC"


async def test_runtime_benchmark_binding_overrides_agent_and_repair_output():
    from agent_runtime.workflow.research import workflow as research_workflow

    initial = _strategies()
    bound = research_workflow._bind_runtime_benchmark(initial, "SPY")
    assert {family.benchmark for family in bound.families} == {"SPY"}

    async def model_repair(*args, **kwargs):
        del args, kwargs
        return _strategies().model_copy(
            update={
                "families": tuple(
                    family.model_copy(update={"benchmark": "QQQ"})
                    for family in _strategies().families
                )
            }
        )

    repair = research_workflow._repair_strategy_researcher(model_repair, "SPY")
    repaired = await repair(_research_input(), _theses(), ("synthetic error",), bound)

    assert {family.benchmark for family in repaired.families} == {"SPY"}


def test_preflight_normalizes_only_scalar_parameter_value_accesses():
    result = StrategyResearchResult(
        families=(
            _family("momentum", "thesis-momentum", WRAPPED_MOMENTUM_CODE),
            _family("volume", "thesis-volume", WRAPPED_VOLUME_CODE),
        )
    )

    report = preflight_strategy_research(result)

    assert [family.status for family in report.families] == [
        PreflightFamilyStatus.ACCEPTED,
        PreflightFamilyStatus.ACCEPTED,
    ]
    assert all(
        not configuration.errors
        for family in report.families
        for configuration in family.configurations
    )
    assert all(
        "['value']" not in family.strategy_code
        and '["value"]' not in family.strategy_code
        and "parameters['lookback']" in family.strategy_code
        and family.family_hash == family.canonical_hash()
        for family in report.accepted_families
    )

    unrelated = preflight_strategy_research(_strategies(UNRELATED_VALUE_CODE))
    assert unrelated.accepted_families[0].strategy_code == UNRELATED_VALUE_CODE


def test_preflight_reports_look_ahead_and_does_not_freeze_the_bad_family():
    future_code = """\
def generate_signals(data, parameters):
    return data["close"].shift(-parameters["lookback"]).gt(0)
"""

    report = preflight_strategy_research(_strategies(future_code))

    failed, safe = report.families
    assert failed.status is PreflightFamilyStatus.REJECTED
    assert failed.frozen_family is None
    assert any("Negative shift" in error for error in failed.family_errors)
    assert safe.status is PreflightFamilyStatus.ACCEPTED


def test_parameter_key_extraction_requires_literal_mapping_accesses():
    code = """\
def generate_signals(data, parameters):
    field = "close"
    return data[parameters[field]].gt(parameters.get("threshold"))
"""

    keys, dynamic = extract_static_parameter_keys(code)

    assert keys == frozenset({"threshold"})
    assert dynamic == ("parameters[...]",)

    report = preflight_strategy_research(_strategies(code))
    family = report.families[0]
    assert family.status is PreflightFamilyStatus.REJECTED
    assert any("dynamically addresses parameters" in error for error in family.family_errors)
    assert any("lookback" in error for item in family.configurations for error in item.errors)


def test_preflight_attributes_a_dry_run_output_failure_to_each_configuration():
    bad_output = """\
def generate_signals(data, parameters):
    return pd.Series(["BUY"] * parameters["lookback"], index=data.index)
"""

    report = preflight_strategy_research(_strategies(bad_output))

    family = report.families[0]
    assert family.status is PreflightFamilyStatus.REJECTED
    assert all(
        any("dry-run failed" in error for error in item.errors)
        for item in family.configurations
    )


def test_preflight_explains_symbol_mapping_dry_run_failures():
    report = preflight_strategy_research(_strategies(SYMBOL_MAPPING_CODE))

    family = report.families[0]
    assert family.status is PreflightFamilyStatus.REJECTED
    assert all(
        any(
            "one symbol's pandas DataFrame (not a symbol mapping)" in error
            and "same-length pandas Series" in error
            and "Series.sort_values()" in error
            for error in configuration.errors
        )
        for configuration in family.configurations
    )


def test_preflight_keeps_imports_as_static_errors():
    report = preflight_strategy_research(_strategies(IMPORTING_CODE))

    family = report.families[0]
    assert family.status is PreflightFamilyStatus.REJECTED
    assert any("Imports are not allowed" in error for error in family.family_errors)
    assert all(not configuration.errors for configuration in family.configurations)


async def test_preflight_repairs_once_then_freezes_the_complete_repaired_result():
    missing_parameter = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["missing"]).gt(0)
"""
    errors_seen: tuple[str, ...] = ()

    async def repair(
        research_input,
        thesis_result,
        repair_errors: tuple[str, ...],
        previous_result,
    ):
        nonlocal errors_seen
        del research_input, thesis_result, previous_result
        errors_seen = repair_errors
        return _strategies()

    report = await run_strategy_preflight(
        _research_input(),
        _theses(),
        _strategies(missing_parameter),
        strategy_researcher=repair,
    )

    assert report.repair_attempted is True
    assert report.initial_repair_errors == errors_seen
    assert any("missing" in error for error in errors_seen)
    assert len(report.accepted_families) == 2
    assert all(family.family_hash for family in report.accepted_families)


async def test_preflight_does_not_repair_normalized_scalar_parameter_accesses():
    result = StrategyResearchResult(
        families=(
            _family("momentum", "thesis-momentum", WRAPPED_MOMENTUM_CODE),
            _family("volume", "thesis-volume", WRAPPED_VOLUME_CODE),
        )
    )

    async def should_not_repair(*args, **kwargs):
        del args, kwargs
        raise AssertionError("normalized scalar parameter access must not repair")

    report = await run_strategy_preflight(
        _research_input(),
        _theses(),
        result,
        strategy_researcher=should_not_repair,
    )

    assert report.repair_attempted is False
    assert len(report.accepted_families) == 2


async def test_preflight_rejects_invalid_families_after_its_single_repair():
    missing_parameter = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["missing"]).gt(0)
"""
    calls = 0

    async def unrepaired(
        research_input,
        thesis_result,
        repair_errors,
        previous_result,
    ):
        nonlocal calls
        del research_input, thesis_result, repair_errors, previous_result
        calls += 1
        return _strategies(missing_parameter)

    report = await run_strategy_preflight(
        _research_input(),
        _theses(),
        _strategies(missing_parameter),
        strategy_researcher=unrepaired,
    )

    assert calls == 1
    assert report.repair_attempted is True
    assert report.rejected_family_ids == ("momentum",)
    assert [family.family_id for family in report.accepted_families] == ["volume"]


async def test_preflight_returns_insufficient_research_evidence_when_none_survive():
    missing_parameter = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["missing"]).gt(0)
"""
    initial = _strategies(missing_parameter)
    invalid = initial.model_copy(
        update={
            "families": (
                initial.families[0],
                initial.families[1].model_copy(
                    update={"strategy_code": missing_parameter}
                ),
            )
        }
    )

    async def unrepaired(
        research_input,
        thesis_result,
        repair_errors,
        previous_result,
    ):
        del research_input, thesis_result, repair_errors, previous_result
        return invalid

    report = await run_strategy_preflight(
        _research_input(),
        _theses(),
        invalid,
        strategy_researcher=unrepaired,
    )

    assert report.outcome is PreflightOutcome.INSUFFICIENT_RESEARCH_EVIDENCE
    assert report.accepted_families == ()
