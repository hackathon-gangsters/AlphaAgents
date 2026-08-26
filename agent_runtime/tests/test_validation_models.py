"""Offline Phase 0 tests for the Validation Team contracts and SDK spike."""

from __future__ import annotations

import json

import pytest
from google.antigravity.tools.tool_runner import ToolRunner
from pydantic import ValidationError

from agent_runtime.tests.fixtures.validation import (
    EXPECTED_EXPERIMENT_SPEC,
    EXPECTED_SPEC_HASH,
    FROZEN_HYPOTHESIS,
)
from agent_runtime.workflow.validation.models import ExperimentSpec, FrozenHypothesis


def inspect_experiment_spec(spec: ExperimentSpec) -> dict[str, str]:
    """Minimal planner-tool spike: typed input, JSON-serializable output."""
    return {"experiment_id": spec.experiment_id, "spec_hash": spec.spec_hash or ""}


def test_frozen_hypothesis_round_trips_through_json():
    restored = FrozenHypothesis.model_validate_json(FROZEN_HYPOTHESIS.model_dump_json())
    assert restored == FROZEN_HYPOTHESIS
    assert isinstance(restored.universe, tuple)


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
