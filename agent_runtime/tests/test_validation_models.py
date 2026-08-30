"""Offline Phase 0 tests for the Validation Team contracts and SDK spike."""

from __future__ import annotations

import json
from datetime import date

import pytest
from google.antigravity.tools.tool_runner import ToolRunner
from pydantic import ValidationError

from agent_runtime.tests.fixtures.validation import (
    EXPECTED_EXPERIMENT_SPEC,
    EXPECTED_SPEC_HASH,
    FROZEN_HYPOTHESIS,
)
from agent_runtime.workflow.validation.models import (
    ExperimentSpec,
    FrozenHypothesis,
    ParameterVariantSpec,
    ScalarParameter,
)
from agent_runtime.workflow.validation.specification import (
    build_standard_experiment_spec,
)


def inspect_experiment_spec(spec: ExperimentSpec) -> dict[str, str]:
    """Minimal planner-tool spike: typed input, JSON-serializable output."""
    return {"experiment_id": spec.experiment_id, "spec_hash": spec.spec_hash or ""}


def test_frozen_hypothesis_round_trips_through_json():
    restored = FrozenHypothesis.model_validate_json(FROZEN_HYPOTHESIS.model_dump_json())
    assert restored == FROZEN_HYPOTHESIS
    assert isinstance(restored.universe, tuple)


def test_legacy_frozen_hypothesis_alias_deserializes_without_rewriting():
    legacy = FROZEN_HYPOTHESIS.model_copy(update={"benchmark": "SPX"})

    restored = FrozenHypothesis.model_validate_json(legacy.model_dump_json())

    assert restored.benchmark == "SPX"


def test_experiment_spec_round_trips_and_hash_is_canonical():
    serialized = EXPECTED_EXPERIMENT_SPEC.model_dump_json()
    restored = ExperimentSpec.model_validate_json(serialized)

    assert restored == EXPECTED_EXPERIMENT_SPEC
    assert restored.spec_hash == EXPECTED_SPEC_HASH
    assert restored.spec_hash == EXPECTED_EXPERIMENT_SPEC.spec_hash
    assert restored.spec_hash == restored.canonical_hash()


def test_canonical_hash_is_stable_for_equivalent_specs():
    first = ExperimentSpec.model_validate(EXPECTED_EXPERIMENT_SPEC.model_dump())
    second = ExperimentSpec.model_validate_json(
        EXPECTED_EXPERIMENT_SPEC.model_dump_json()
    )

    assert first.spec_hash == second.spec_hash
    assert first.canonical_json() == second.canonical_json()


def test_standard_competition_spec_is_deterministic_and_compact():
    spec = build_standard_experiment_spec(FROZEN_HYPOTHESIS, date(2025, 1, 1))

    assert spec == EXPECTED_EXPERIMENT_SPEC
    assert spec.parameter_variants == ()
    assert spec.market_data.test_start_date == date(2021, 1, 1)
    assert spec.market_data.test_end_date == date(2024, 12, 31)
    assert [item.variant_id for item in spec.transaction_cost_variants] == [
        "cost_20bps"
    ]
    assert [item.variant_id for item in spec.execution_delay_variants] == ["delay_1d"]
    assert [item.variant_id for item in spec.liquidity_variants] == ["liquidity_2x"]
    assert [item.subperiod_id for item in spec.subperiods] == ["2021_2022", "2023_2024"]
    assert (
        2
        + len(spec.transaction_cost_variants)
        + len(spec.execution_delay_variants)
        + len(spec.liquidity_variants)
        + len(spec.subperiods)
    ) == 7


def test_standard_spec_automatically_requests_liquidity_warmup_history():
    short_warmup_hypothesis = FROZEN_HYPOTHESIS.model_copy(
        update={"warmup_trading_days": 0}
    )

    spec = build_standard_experiment_spec(short_warmup_hypothesis, date(2025, 1, 1))

    assert spec.market_data.warmup_trading_days == 30


def test_standard_spec_freezes_research_parameter_variants_without_changing_default():
    variants = (
        ParameterVariantSpec(
            variant_id="shorter_lookback",
            parameters={
                "lookback_trading_days": ScalarParameter(
                    value=63,
                    description="Shorter preregistered momentum lookback.",
                    unit="trading_days",
                ),
                "entry_percentile": FROZEN_HYPOTHESIS.parameters[
                    "entry_percentile"
                ],
            },
            rationale="Research discovery's low parameter configuration.",
        ),
    )

    direct_spec = build_standard_experiment_spec(
        FROZEN_HYPOTHESIS, date(2025, 1, 1)
    )
    research_spec = build_standard_experiment_spec(
        FROZEN_HYPOTHESIS,
        date(2025, 1, 1),
        parameter_variants=variants,
    )

    assert direct_spec == EXPECTED_EXPERIMENT_SPEC
    assert research_spec.parameter_variants == variants
    assert research_spec.strategy_code == FROZEN_HYPOTHESIS.strategy_code
    assert research_spec.baseline_parameters == FROZEN_HYPOTHESIS.parameters
    assert research_spec.spec_hash != direct_spec.spec_hash


def test_parameter_variants_must_supply_every_baseline_parameter():
    incomplete_variant = ParameterVariantSpec(
        variant_id="shorter_lookback",
        parameters={
            "lookback_trading_days": ScalarParameter(
                value=63,
                description="Shorter preregistered momentum lookback.",
                unit="trading_days",
            ),
        },
        rationale="An intentionally incomplete sensitivity setting.",
    )

    with pytest.raises(ValidationError, match="exactly the baseline parameter names"):
        ExperimentSpec.model_validate(
            {
                **EXPECTED_EXPERIMENT_SPEC.model_dump(),
                "parameter_variants": [incomplete_variant],
                "spec_hash": None,
            }
        )


def test_unknown_and_missing_material_fields_fail_structurally():
    with pytest.raises(ValidationError) as unknown:
        FrozenHypothesis.model_validate(
            {**FROZEN_HYPOTHESIS.model_dump(), "unplanned_field": "not allowed"}
        )
    assert "unplanned_field" in str(unknown.value)

    incomplete = FROZEN_HYPOTHESIS.model_dump()
    incomplete.pop("benchmark")
    with pytest.raises(ValidationError) as missing:
        FrozenHypothesis.model_validate(incomplete)
    assert "benchmark" in str(missing.value)

    incomplete = FROZEN_HYPOTHESIS.model_dump()
    incomplete.pop("strategy_code")
    with pytest.raises(ValidationError) as missing_strategy:
        FrozenHypothesis.model_validate(incomplete)
    assert "strategy_code" in str(missing_strategy.value)


@pytest.mark.parametrize(
    ("changes", "expected_error"),
    [
        ({"warmup_trading_days": -1}, "warmup_trading_days"),
        ({"max_positions": 6}, "max_positions cannot exceed universe size"),
        (
            {
                "strategy_code": (
                    "def generate_signals(data, parameters):\n"
                    "    return data['close'].shift(-1).gt(0)\n"
                )
            },
            "future-looking",
        ),
    ],
)
def test_executable_hypothesis_rejects_invalid_strategy_contract(
    changes, expected_error
):
    with pytest.raises(ValidationError, match=expected_error):
        FrozenHypothesis.model_validate({**FROZEN_HYPOTHESIS.model_dump(), **changes})


def test_standard_spec_rejects_a_future_as_of_date():
    with pytest.raises(ValueError, match="as_of_date cannot be in the future"):
        build_standard_experiment_spec(FROZEN_HYPOTHESIS, date(2999, 1, 1))


@pytest.mark.asyncio
async def test_antigravity_tool_runner_coerces_spec_json_and_returns_json_result():
    runner = ToolRunner([inspect_experiment_spec])
    result = await runner.execute(
        "inspect_experiment_spec",
        spec=EXPECTED_EXPERIMENT_SPEC.model_dump(mode="json"),
    )

    assert result == {
        "experiment_id": EXPECTED_EXPERIMENT_SPEC.experiment_id,
        "spec_hash": EXPECTED_EXPERIMENT_SPEC.spec_hash,
    }
    assert json.loads(json.dumps(result)) == result
