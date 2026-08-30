"""Offline coverage for the sequential Research validation campaign summary."""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import pytest

from agent_runtime.tests import test_research_selection as selection_fixtures
from agent_runtime.tests.test_validation_report import _review
from agent_runtime.workflow.research import results as research_results
from agent_runtime.workflow.research.models import (
    CampaignOutcome,
    CampaignWindows,
    ArtifactStatus,
    CandidateValidationResult,
    ResearchCampaignResult,
    SelectedStrategy,
    SelectionReason,
    StrategySelection,
    StrategyFamilyArtifactRecord,
    StrategyResearchStatus,
    ThesisArtifactRecord,
    ThesisStrategyRecord,
)
from agent_runtime.workflow.research.results import run_validation_campaign
from agent_runtime.workflow.research.selection import (
    add_selection_diagnostics,
    build_validation_candidates,
)
from agent_runtime.workflow.validation.models import ExperimentSpec
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult


def _windows() -> CampaignWindows:
    return CampaignWindows(
        discovery_start_date=date(2014, 1, 1),
        discovery_end_date=date(2021, 12, 31),
        validation_start_date=date(2022, 1, 1),
        validation_end_date=date(2025, 12, 31),
    )


def _inputs(*, two_finalists: bool = True):
    discovery, families, theses = selection_fixtures._discovery(
        second_family_eligible=two_finalists,
        first_family_high_completed=True,
    )
    prepared = add_selection_diagnostics(discovery)
    selections = [
        selection_fixtures._selection(
            "momentum-baseline",
            "momentum",
            "diagnostics.momentum-baseline.positive_subperiod_count",
        ).selections[0]
    ]
    if two_finalists:
        selections.append(
            SelectedStrategy(
                candidate_id="volume-baseline",
                family_id="volume",
                reasons=(
                    SelectionReason(
                        text="The second family also meets the fixed gates.",
                        evidence_refs=(
                            "diagnostics.volume-baseline.positive_subperiod_count",
                        ),
                    ),
                ),
            )
        )
    selection = StrategySelection(selections=tuple(selections))
    finalists = build_validation_candidates(selection, prepared, theses, families)
    return prepared, families, theses, selection, finalists


def _validation_result(hypothesis_id: str, outcome: str) -> ValidationRunResult:
    """Return the tiny boundary projection needed by campaign summary tests.

    Individual Validation Team behavior is covered by its own tests.  Construct
    the immutable final boundary directly here to keep campaign tests offline
    and focused on preserving independent verdicts.
    """
    base = _base_review()
    spec_payload = base.experiment.frozen_spec.model_dump()
    spec_payload.update(
        {
            "experiment_id": f"campaign-{hypothesis_id}",
            "hypothesis_id": hypothesis_id,
            "spec_hash": None,
        }
    )
    spec = ExperimentSpec.model_validate(spec_payload)
    assert base.experiment.evidence is not None
    evidence = base.experiment.evidence.model_copy(
        update={
            "experiment": base.experiment.evidence.experiment.model_copy(
                update={
                    "experiment_id": spec.experiment_id,
                    "hypothesis_id": hypothesis_id,
                    "spec_hash": spec.spec_hash,
                }
            )
        }
    )
    experiment = base.experiment.model_copy(
        update={
            "experiment_id": spec.experiment_id,
            "hypothesis_id": hypothesis_id,
            "frozen_spec": spec,
            "spec_hash": spec.spec_hash,
            "evidence": evidence,
        }
    )
    verdict = base.verdict.model_copy(update={"outcome": outcome})
    review = base.model_copy(update={"experiment": experiment, "verdict": verdict})
    return ValidationRunResult(
        experiment=review.experiment,
        investigator_reports=review.investigator_reports,
        verdict=review.verdict,
        report=compile_validation_report(review),
    )


def _completed_campaign_result() -> ResearchCampaignResult:
    discovery, families, theses, selection, finalists = _inputs()
    validations = tuple(
        CandidateValidationResult(
            hypothesis_id=finalist.hypothesis.hypothesis_id,
            result=_validation_result(finalist.hypothesis.hypothesis_id, "SUPPORTED"),
        )
        for finalist in finalists
    )
    return ResearchCampaignResult(
        outcome=CampaignOutcome.COMPLETED,
        campaign_id=discovery.specification.campaign_id,
        windows=_windows(),
        thesis_records=_thesis_records(theses),
        strategy_records=_strategy_records(families),
        discovery=discovery,
        selection=selection,
        validation_candidates=finalists,
        candidate_validations=validations,
    )


@lru_cache(maxsize=1)
def _base_review():
    return _review()


def _thesis_records(theses):
    return tuple(
        ThesisArtifactRecord(slot_id=f"thesis-{index}", status=ArtifactStatus.ACCEPTED, thesis=thesis)
        for index, thesis in enumerate(theses, start=1)
    )


def _strategy_records(families):
    return tuple(
        ThesisStrategyRecord(
            thesis_id=family.thesis_id,
            status=StrategyResearchStatus.COMPLETED,
            family_records=(
                StrategyFamilyArtifactRecord(
                    slot_id=f"family-{index}",
                    thesis_id=family.thesis_id,
                    status=ArtifactStatus.ACCEPTED,
                    family=family,
                ),
            ),
        )
        for index, family in enumerate(families, start=1)
    )


async def test_campaign_runs_two_finalists_sequentially_and_preserves_verdicts():
    discovery, families, theses, selection, finalists = _inputs()
    calls: list[str] = []
    results = {
        finalists[0].hypothesis.hypothesis_id: _validation_result(
            finalists[0].hypothesis.hypothesis_id, "MIXED"
        ),
        finalists[1].hypothesis.hypothesis_id: _validation_result(
            finalists[1].hypothesis.hypothesis_id, "SUPPORTED"
        ),
    }

    async def fake_validate(finalist, as_of_date):
        assert as_of_date == date(2026, 8, 27)
        calls.append(finalist.hypothesis.hypothesis_id)
        return results[finalist.hypothesis.hypothesis_id]

    campaign = await run_validation_campaign(
        campaign_id=discovery.specification.campaign_id,
        windows=_windows(),
        thesis_records=_thesis_records(theses),
        strategy_records=_strategy_records(families),
        discovery=discovery,
        selection=selection,
        validation_candidates=finalists,
        as_of_date=date(2026, 8, 27),
        validate_candidate=fake_validate,
    )

    assert calls == [item.hypothesis.hypothesis_id for item in finalists]
    assert campaign.outcome is CampaignOutcome.COMPLETED
    assert [item.result.verdict.outcome for item in campaign.candidate_validations] == [
        "MIXED",
        "SUPPORTED",
    ]
    assert (
        campaign.candidate_validations[0].result is results[finalists[0].hypothesis.hypothesis_id]
    )
    assert (
        campaign.candidate_validations[1].result is results[finalists[1].hypothesis.hypothesis_id]
    )


async def test_campaign_keeps_going_after_insufficient_validation():
    discovery, families, theses, selection, finalists = _inputs()
    calls: list[str] = []

    async def fake_validate(finalist, as_of_date):
        del as_of_date
        calls.append(finalist.hypothesis.hypothesis_id)
        outcome = "INSUFFICIENT_EVIDENCE" if len(calls) == 1 else "MIXED"
        return _validation_result(finalist.hypothesis.hypothesis_id, outcome)

    campaign = await run_validation_campaign(
        campaign_id=discovery.specification.campaign_id,
        windows=_windows(),
        thesis_records=_thesis_records(theses),
        strategy_records=_strategy_records(families),
        discovery=discovery,
        selection=selection,
        validation_candidates=finalists,
        as_of_date=date(2026, 1, 1),
        validate_candidate=fake_validate,
    )

    assert calls == [item.hypothesis.hypothesis_id for item in finalists]
    assert campaign.outcome is CampaignOutcome.COMPLETED
    assert [item.result.verdict.outcome for item in campaign.candidate_validations] == [
        "INSUFFICIENT_EVIDENCE",
        "MIXED",
    ]


async def test_campaign_completes_when_a_finalist_is_not_supported():
    discovery, families, theses, selection, finalists = _inputs(two_finalists=False)

    async def fake_validate(finalist, as_of_date):
        del as_of_date
        return _validation_result(finalist.hypothesis.hypothesis_id, "NOT_SUPPORTED")

    campaign = await run_validation_campaign(
        campaign_id=discovery.specification.campaign_id,
        windows=_windows(),
        thesis_records=_thesis_records(theses),
        strategy_records=_strategy_records(families),
        discovery=discovery,
        selection=selection,
        validation_candidates=finalists,
        as_of_date=date(2026, 1, 1),
        validate_candidate=fake_validate,
    )

    assert campaign.outcome is CampaignOutcome.COMPLETED
    assert len(campaign.candidate_validations) == 1
    assert campaign.candidate_validations[0].result.verdict.outcome == "NOT_SUPPORTED"


async def test_no_finalist_short_circuits_before_validation():
    discovery, families, theses = selection_fixtures._discovery(
        first_family_eligible=False,
        second_family_eligible=False,
    )

    async def should_not_run(*args, **kwargs):
        del args, kwargs
        raise AssertionError("validation must not run without finalists")

    campaign = await run_validation_campaign(
        campaign_id=discovery.specification.campaign_id,
        windows=_windows(),
        thesis_records=_thesis_records(theses),
        strategy_records=_strategy_records(families),
        discovery=discovery,
        selection=None,
        validation_candidates=(),
        as_of_date=date(2026, 1, 1),
        validate_candidate=should_not_run,
    )

    assert campaign.outcome is CampaignOutcome.NO_ELIGIBLE_STRATEGIES
    assert campaign.candidate_validations == ()


async def test_candidate_validation_passes_frozen_parameter_variants(monkeypatch):
    _, _, _, _, finalists = _inputs(two_finalists=False)
    finalist = finalists[0]
    seen: dict[str, object] = {}

    async def fake_pipeline(hypothesis, *, as_of_date, parameter_variants):
        seen["hypothesis"] = hypothesis
        seen["as_of_date"] = as_of_date
        seen["parameter_variants"] = parameter_variants
        return _base_review()

    monkeypatch.setattr(research_results, "run_validation_pipeline", fake_pipeline)

    result = await research_results._run_candidate_validation(finalist, date(2026, 1, 1))

    assert seen == {
        "hypothesis": finalist.hypothesis,
        "as_of_date": date(2026, 1, 1),
        "parameter_variants": finalist.parameter_variants,
    }
    assert result.report.experiment_id == result.experiment.experiment_id


async def test_campaign_rejects_an_as_of_date_with_different_windows():
    discovery, families, theses, selection, finalists = _inputs(two_finalists=False)

    async def should_not_run(*args, **kwargs):
        del args, kwargs
        raise AssertionError("window mismatch must stop before validation")

    with pytest.raises(ValueError, match="windows"):
        await run_validation_campaign(
            campaign_id=discovery.specification.campaign_id,
            windows=_windows(),
            thesis_records=_thesis_records(theses),
            strategy_records=_strategy_records(families),
            discovery=discovery,
            selection=selection,
            validation_candidates=finalists,
            as_of_date=date(2025, 1, 1),
            validate_candidate=should_not_run,
        )


def test_completed_campaign_rejects_missing_or_duplicate_validation_records():
    campaign = _completed_campaign_result()

    with pytest.raises(ValueError, match="every ordered validation candidate"):
        ResearchCampaignResult.model_validate(
            {**campaign.model_dump(), "candidate_validations": campaign.candidate_validations[:1]}
        )
    with pytest.raises(ValueError, match="validation hypothesis IDs must be unique"):
        ResearchCampaignResult.model_validate(
            {
                **campaign.model_dump(),
                "candidate_validations": (campaign.candidate_validations[0], campaign.candidate_validations[0]),
            }
        )


def test_completed_campaign_rejects_reordered_or_cross_campaign_records():
    campaign = _completed_campaign_result()

    with pytest.raises(ValueError, match="every ordered validation candidate"):
        ResearchCampaignResult.model_validate(
            {**campaign.model_dump(), "candidate_validations": tuple(reversed(campaign.candidate_validations))}
        )

    first_candidate = campaign.validation_candidates[0]
    cross_campaign_candidate = first_candidate.model_copy(
        update={
            "discovery_lineage": first_candidate.discovery_lineage.model_copy(
                update={"campaign_id": "other-campaign"}
            )
        }
    )
    with pytest.raises(ValueError, match="validation candidate lineage"):
        ResearchCampaignResult.model_validate(
            {
                **campaign.model_dump(),
                "validation_candidates": (cross_campaign_candidate, campaign.validation_candidates[1]),
            }
        )
