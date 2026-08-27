"""Offline coverage for the sequential Research validation campaign gate."""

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
    FinalistValidationResult,
    SelectedStrategy,
    SelectionReason,
    StrategySelection,
)
from agent_runtime.workflow.research.results import (
    apply_campaign_gate,
    run_validation_campaign,
)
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
            "momentum-base",
            "momentum",
            "diagnostics.momentum-base.positive_subperiod_count",
        ).selections[0]
    ]
    if two_finalists:
        selections.append(
            SelectedStrategy(
                candidate_id="volume-low",
                family_id="volume",
                discovery_rank=2,
                reasons=(
                    SelectionReason(
                        text="The second family also meets the fixed gates.",
                        evidence_refs=(
                            "diagnostics.volume-low.positive_subperiod_count",
                        ),
                    ),
                ),
            )
        )
    selection = StrategySelection(selections=tuple(selections))
    finalists = build_validation_candidates(selection, prepared, theses, families)
    return prepared, families, theses, selection, finalists


def _validation_result(hypothesis_id: str, outcome: str) -> ValidationRunResult:
    """Return the tiny boundary projection needed by the campaign gate.

    Individual Validation Team behavior is covered by its own tests.  Construct
    the immutable final boundary directly here to keep campaign tests offline
    and focused on rank/outcome policy.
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


@lru_cache(maxsize=1)
def _base_review():
    return _review()


async def test_campaign_runs_two_finalists_sequentially_and_prefers_supported():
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
        theses=theses,
        strategy_families=families,
        discovery=discovery,
        selection=selection,
        finalists=finalists,
        as_of_date=date(2026, 8, 27),
        validate_finalist=fake_validate,
    )

    assert calls == [item.hypothesis.hypothesis_id for item in finalists]
    assert campaign.outcome is CampaignOutcome.SUPPORTED
    assert campaign.selected_hypothesis_id == finalists[1].hypothesis.hypothesis_id
    assert (
        campaign.validations[0].result is results[finalists[0].hypothesis.hypothesis_id]
    )
    assert (
        campaign.validations[1].result is results[finalists[1].hypothesis.hypothesis_id]
    )


async def test_campaign_keeps_going_after_insufficient_validation_and_uses_mixed_fallback():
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
        theses=theses,
        strategy_families=families,
        discovery=discovery,
        selection=selection,
        finalists=finalists,
        as_of_date=date(2026, 1, 1),
        validate_finalist=fake_validate,
    )

    assert calls == [item.hypothesis.hypothesis_id for item in finalists]
    assert campaign.outcome is CampaignOutcome.MIXED_FALLBACK
    assert campaign.selected_hypothesis_id == finalists[1].hypothesis.hypothesis_id


async def test_campaign_with_one_finalist_and_all_vetoes_has_no_selection():
    discovery, families, theses, selection, finalists = _inputs(two_finalists=False)

    async def fake_validate(finalist, as_of_date):
        del as_of_date
        return _validation_result(finalist.hypothesis.hypothesis_id, "NOT_SUPPORTED")

    campaign = await run_validation_campaign(
        campaign_id=discovery.specification.campaign_id,
        windows=_windows(),
        theses=theses,
        strategy_families=families,
        discovery=discovery,
        selection=selection,
        finalists=finalists,
        as_of_date=date(2026, 1, 1),
        validate_finalist=fake_validate,
    )

    assert campaign.outcome is CampaignOutcome.NO_VALIDATED_STRATEGY
    assert campaign.selected_hypothesis_id is None
    assert len(campaign.validations) == 1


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
        theses=theses,
        strategy_families=families,
        discovery=discovery,
        selection=None,
        finalists=(),
        as_of_date=date(2026, 1, 1),
        validate_finalist=should_not_run,
    )

    assert campaign.outcome is CampaignOutcome.NO_ELIGIBLE_FINALISTS
    assert campaign.validations == ()


async def test_finalist_validation_passes_frozen_parameter_variants(monkeypatch):
    _, _, _, _, finalists = _inputs(two_finalists=False)
    finalist = finalists[0]
    seen: dict[str, object] = {}

    async def fake_pipeline(hypothesis, *, as_of_date, parameter_variants):
        seen["hypothesis"] = hypothesis
        seen["as_of_date"] = as_of_date
        seen["parameter_variants"] = parameter_variants
        return _base_review()

    monkeypatch.setattr(research_results, "run_validation_pipeline", fake_pipeline)

    result = await research_results._run_finalist_validation(finalist, date(2026, 1, 1))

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
            theses=theses,
            strategy_families=families,
            discovery=discovery,
            selection=selection,
            finalists=finalists,
            as_of_date=date(2025, 1, 1),
            validate_finalist=should_not_run,
        )


def test_campaign_gate_uses_discovery_rank_without_validation_metrics():
    validations = (
        FinalistValidationResult(
            hypothesis_id="rank-one",
            discovery_rank=1,
            result=_validation_result("rank-one", "MIXED"),
        ),
        FinalistValidationResult(
            hypothesis_id="rank-two",
            discovery_rank=2,
            result=_validation_result("rank-two", "MIXED"),
        ),
    )

    assert apply_campaign_gate(validations) == (
        CampaignOutcome.MIXED_FALLBACK,
        "rank-one",
    )
    with pytest.raises(ValueError, match="consecutive"):
        apply_campaign_gate(
            (
                validations[0],
                validations[1].model_copy(update={"discovery_rank": 3}),
            )
        )
