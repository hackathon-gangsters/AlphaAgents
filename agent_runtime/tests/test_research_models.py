"""Offline contract tests for the first Research workflow implementation step."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from agent_runtime.backtest.contracts import MarketDataRequest
from agent_runtime.workflow.research.models import (
    AnalystOutput,
    CandidateThesis,
    CampaignWindows,
    DiscoveryCandidateSpec,
    DiscoveryExperimentSpec,
    EvidenceFinding,
    ResearchEvidence,
    ResearchJobRequest,
    ResearchTeamInput,
    StrategyFamilySpec,
    StrategyParameterSet,
    StrategyResearchResult,
    ThesisResearchResult,
)
from agent_runtime.workflow.research.specification import (
    build_campaign_windows,
    build_discovery_subperiods,
    freeze_strategy_family,
    validate_research_input,
)
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    PortfolioSpec,
    ScalarParameter,
)


STRATEGY_CODE = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["lookback"]).gt(0)
"""


def _research_input(
    *, observation_end_date: date = date(2021, 12, 31)
) -> ResearchTeamInput:
    return ResearchTeamInput(
        research_question="Does medium-term momentum remain useful after costs?",
        analyst_reports=(
            AnalystOutput(
                analyst="market",
                findings=(
                    EvidenceFinding(
                        evidence_id="momentum-study",
                        claim="Momentum premia persisted in the measured universe.",
                    ),
                ),
                limitations=("The evidence is aggregate, not a live forecast.",),
            ),
        ),
        evidence=(
            ResearchEvidence(
                evidence_id="momentum-study",
                observation_end_date=observation_end_date,
                data={
                    "universe": "US large-cap equities",
                    "lookback_months": 12,
                    "result": {"spread_return_pct": 8.2, "period": "2014-2021"},
                },
            ),
        ),
    )


def _thesis(thesis_id: str) -> CandidateThesis:
    return CandidateThesis(
        thesis_id=thesis_id,
        claim="Intermediate-horizon momentum remains an executable hypothesis.",
        mechanism="Investor underreaction causes trends to persist before reversal.",
        rationale="The cited study covers the discovery period.",
        supporting_evidence=("momentum-study",),
        conflicting_evidence=(),
        falsification_criteria=(
            "The strategy does not retain a positive cost-stressed return.",
        ),
    )


def _family(
    *, family_id: str = "momentum", thesis_id: str = "thesis-1"
) -> StrategyFamilySpec:
    return StrategyFamilySpec(
        family_id=family_id,
        thesis_id=thesis_id,
        rationale="Tests the thesis with a fixed close-to-close momentum signal.",
        universe=("AAPL", "MSFT"),
        benchmark="SPY",
        signal_description="Positive trailing close return enters the position.",
        entry_rule="Enter on the next open after a positive trailing return.",
        exit_rule="Exit on the next open after a non-positive trailing return.",
        holding_period="Held while the signal remains positive.",
        strategy_code=STRATEGY_CODE,
        warmup_trading_days=30,
        max_positions=2,
        parameter_sets=(
            StrategyParameterSet(
                parameter_set_id="low",
                parameters={
                    "lookback": ScalarParameter(
                        value=20,
                        description="Trailing return lookback.",
                        unit="trading_days",
                    )
                },
                rationale="Short neighboring lookback.",
            ),
            StrategyParameterSet(
                parameter_set_id="base",
                parameters={
                    "lookback": ScalarParameter(
                        value=30,
                        description="Trailing return lookback.",
                        unit="trading_days",
                    )
                },
                rationale="Evidence-backed base lookback.",
            ),
            StrategyParameterSet(
                parameter_set_id="high",
                parameters={
                    "lookback": ScalarParameter(
                        value=40,
                        description="Trailing return lookback.",
                        unit="trading_days",
                    )
                },
                rationale="Long neighboring lookback.",
            ),
        ),
        limitations=("May underperform in sharp reversals.",),
    )


def test_campaign_windows_use_complete_calendar_years_and_leap_safe_boundaries():
    windows = build_campaign_windows(date(2026, 2, 28))

    assert windows == CampaignWindows(
        discovery_start_date=date(2014, 1, 1),
        discovery_end_date=date(2021, 12, 31),
        validation_start_date=date(2022, 1, 1),
        validation_end_date=date(2025, 12, 31),
        research_cutoff_date=date(2021, 12, 31),
    )
    assert build_campaign_windows(date(2024, 2, 29)) == CampaignWindows(
        discovery_start_date=date(2012, 1, 1),
        discovery_end_date=date(2019, 12, 31),
        validation_start_date=date(2020, 1, 1),
        validation_end_date=date(2023, 12, 31),
        research_cutoff_date=date(2019, 12, 31),
    )

    subperiods = build_discovery_subperiods(windows)
    assert [(item.start_date, item.end_date) for item in subperiods] == [
        (date(2014, 1, 1), date(2015, 12, 31)),
        (date(2016, 1, 1), date(2017, 12, 31)),
        (date(2018, 1, 1), date(2019, 12, 31)),
        (date(2020, 1, 1), date(2021, 12, 31)),
    ]


def test_campaign_windows_reject_overlap_or_a_non_derived_cutoff():
    with pytest.raises(ValidationError, match="cannot overlap"):
        CampaignWindows(
            discovery_start_date=date(2014, 1, 1),
            discovery_end_date=date(2021, 12, 31),
            validation_start_date=date(2021, 12, 31),
            validation_end_date=date(2025, 12, 31),
        )
    with pytest.raises(ValidationError, match="must equal discovery_end_date"):
        CampaignWindows(
            discovery_start_date=date(2014, 1, 1),
            discovery_end_date=date(2021, 12, 31),
            validation_start_date=date(2022, 1, 1),
            validation_end_date=date(2025, 12, 31),
            research_cutoff_date=date(2021, 12, 30),
        )


def test_evidence_ids_must_resolve_once_and_obey_the_research_cutoff():
    research_input = _research_input()
    assert (
        validate_research_input(
            research_input, build_campaign_windows(date(2026, 1, 1))
        )
        == research_input
    )
    assert ResearchJobRequest(
        research_input=research_input, as_of_date=date(2026, 1, 1)
    )
    assert ResearchJobRequest(
        research_input=research_input, as_of_date=date(2026, 1, 1)
    ).benchmark == "SPY"
    assert ResearchJobRequest(
        research_input=research_input,
        as_of_date=date(2026, 1, 1),
        benchmark="SPX",
    ).benchmark == "^GSPC"

    unknown = _research_input().model_dump()
    unknown["analyst_reports"][0]["findings"][0]["evidence_id"] = "missing"
    with pytest.raises(ValidationError, match="unknown evidence"):
        ResearchTeamInput.model_validate(unknown)

    unreferenced = _research_input().model_dump()
    unreferenced["evidence"] += (
        {
            "evidence_id": "unused",
            "observation_end_date": "2021-01-01",
            "data": {"value": 1},
        },
    )
    with pytest.raises(ValidationError, match="must be referenced"):
        ResearchTeamInput.model_validate(unreferenced)

    duplicate = _research_input().model_dump()
    duplicate["evidence"] += (duplicate["evidence"][0].copy(),)
    with pytest.raises(ValidationError, match="evidence IDs must be unique"):
        ResearchTeamInput.model_validate(duplicate)

    late_input = _research_input(observation_end_date=date(2022, 1, 1))
    with pytest.raises(ValidationError, match="exceeds research cutoff"):
        ResearchJobRequest(research_input=late_input, as_of_date=date(2026, 1, 1))

    bypassed = ResearchJobRequest.model_validate(
        {
            "research_input": late_input,
            "as_of_date": date(2026, 1, 1),
        },
        context={"enforce_evidence_cutoff": False},
    )
    assert bypassed.research_input == late_input


def test_evidence_data_rejects_non_json_safe_values():
    with pytest.raises(ValidationError, match="JSON"):
        ResearchEvidence(
            evidence_id="invalid",
            observation_end_date=date(2021, 1, 1),
            data={"not_a_number": float("nan")},
        )


def test_thesis_result_requires_exactly_two_completed_theses():
    result = ThesisResearchResult(
        status="COMPLETED",
        theses=(_thesis("thesis-1"), _thesis("thesis-2")),
    )
    assert len(result.theses) == 2

    with pytest.raises(ValidationError, match="exactly two"):
        ThesisResearchResult(status="COMPLETED", theses=(_thesis("thesis-1"),))
    with pytest.raises(ValidationError, match="fewer than two"):
        ThesisResearchResult(
            status="INSUFFICIENT_EVIDENCE",
            theses=(_thesis("thesis-1"), _thesis("thesis-2")),
        )


def test_strategy_family_requires_ordered_distinct_parameter_neighborhoods():
    family = _family()
    assert [item.parameter_set_id for item in family.parameter_sets] == [
        "low",
        "base",
        "high",
    ]
    assert family.family_hash is None

    mismatched_names = family.model_dump()
    mismatched_names["parameter_sets"][2]["parameters"] = {
        "different_parameter": {
            "value": 40,
            "description": "A different parameter.",
        }
    }
    with pytest.raises(ValidationError, match="identical parameter names"):
        StrategyFamilySpec.model_validate(mismatched_names)

    duplicated_values = family.model_dump()
    duplicated_values["parameter_sets"][2]["parameters"]["lookback"]["value"] = 30
    with pytest.raises(ValidationError, match="every pair"):
        StrategyFamilySpec.model_validate(duplicated_values)

    with pytest.raises(ValidationError, match="at most 2"):
        StrategyResearchResult(
            families=(
                _family(family_id="one", thesis_id="one"),
                _family(family_id="two", thesis_id="two"),
                _family(family_id="three", thesis_id="three"),
            )
        )


def test_research_models_are_immutable_and_reject_unknown_fields():
    family = _family()
    with pytest.raises(ValidationError, match="frozen"):
        family.max_positions = 1
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ResearchTeamInput.model_validate(
            {**_research_input().model_dump(), "unplanned_field": "not allowed"}
        )


def test_family_and_discovery_spec_hashes_are_canonical_and_round_trip():
    family = _family()
    frozen_family = freeze_strategy_family(family)
    assert frozen_family.family_hash == family.canonical_hash()
    assert frozen_family == StrategyFamilySpec.model_validate_json(
        frozen_family.model_dump_json()
    )

    windows = build_campaign_windows(date(2026, 1, 1))
    candidate = DiscoveryCandidateSpec(
        candidate_id="momentum-base",
        family_id=frozen_family.family_id,
        family_hash=frozen_family.family_hash,
        thesis_id=frozen_family.thesis_id,
        parameter_set_id="base",
        universe=frozen_family.universe,
        benchmark=frozen_family.benchmark,
        parameters=frozen_family.parameter_sets[1].parameters,
        strategy_code=frozen_family.strategy_code,
        warmup_trading_days=frozen_family.warmup_trading_days,
        max_positions=frozen_family.max_positions,
    )
    specification = DiscoveryExperimentSpec(
        campaign_id="research-2026",
        market_data=MarketDataRequest(
            test_start_date=windows.discovery_start_date,
            test_end_date=windows.discovery_end_date,
            date_selection_rationale="Eight completed years preceding validation.",
            warmup_trading_days=frozen_family.warmup_trading_days,
            auto_adjust=True,
            actions=False,
            repair=False,
            prepost=False,
        ),
        subperiods=build_discovery_subperiods(windows),
        candidates=(candidate,),
        portfolio=PortfolioSpec(
            initial_capital=100_000,
            position_sizing="equal_weight",
            max_positions=frozen_family.max_positions,
            fill_timing="next_day_open",
            transaction_cost_bps=10,
        ),
        cost_stress=CostVariantSpec(
            variant_id="cost_20bps",
            transaction_cost_bps=20,
            rationale="Fixed discovery transaction-cost stress.",
        ),
        delay_stress=DelayVariantSpec(
            variant_id="delay_1d",
            execution_delay_trading_days=1,
            rationale="Fixed discovery execution-delay stress.",
        ),
    )

    restored = DiscoveryExperimentSpec.model_validate_json(
        specification.model_dump_json()
    )
    assert restored == specification
    assert restored.spec_hash == specification.canonical_hash()
    assert restored.canonical_json() == specification.canonical_json()
