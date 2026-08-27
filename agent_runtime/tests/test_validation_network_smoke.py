"""Opt-in live Yahoo smoke coverage for the validation data boundary.

This stays out of normal test runs because Yahoo Finance availability and
historical responses are external state.  It uses a fixed completed window and
the complete deterministic experiment runner, so a successful run proves that
the returned provenance, coverage, and data hash survive baseline and variant
execution.
"""

from __future__ import annotations

import os

import pytest

from agent_runtime.tests.test_validation_experiment import _spec
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner


pytestmark = pytest.mark.network


@pytest.mark.skipif(
    os.getenv("RUN_VALIDATION_NETWORK_SMOKE") != "1",
    reason="set RUN_VALIDATION_NETWORK_SMOKE=1 to call Yahoo Finance",
)
def test_fixed_date_yahoo_validation_smoke_records_shared_data_provenance():
    spec = _spec(experiment_id="phase-8-live-yahoo-smoke").model_copy(
        update={
            "universe": ("AAPL", "MSFT"),
            "spec_hash": None,
        }
    )
    result = ValidationExperimentRunner(
        max_attempts=1,
        max_acquisition_attempts=2,
    ).run(spec)

    assert result.status == "completed", result.failure
    assert result.data_snapshot is not None
    assert result.evidence is not None
    assert result.data_snapshot.request.test_start_date.isoformat() == "2024-01-02"
    assert result.data_snapshot.request.test_end_date.isoformat() == "2024-01-12"
    assert {coverage.symbol for coverage in result.data_snapshot.coverage} == {
        "AAPL",
        "MSFT",
        "SPY",
    }
    assert result.evidence.experiment.data_hash == result.data_snapshot.data_hash
    assert result.completed_runs is not None
    assert result.completed_runs.baseline.config.market_data == result.data_snapshot.request
    assert result.completed_runs.benchmark.config.market_data == result.data_snapshot.request
