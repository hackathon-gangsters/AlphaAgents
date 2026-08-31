"""Tests for the event-to-job mapping.

The router is a pure function, so what a detected event becomes is asserted
directly — no Inngest, no Redis, no model call.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.detector.router import job_spec_for, research_question_for
from agent_runtime.models import JobSpec, WorkflowKind

OBSERVED = datetime(2026, 8, 28, 21, 30, tzinfo=UTC)


def _event(kind: EventKind, **overrides) -> DetectedEvent:
    defaults = {
        "event_id": f"{kind.value}:NVDA:2026-08-28",
        "kind": kind,
        "symbol": "NVDA",
        "observed_at": OBSERVED,
        "event_date": date(2026, 8, 28),
        "severity": 0.6,
        "headline": "NVDA fell 10.36% on 2026-08-28, a 3.7-sigma move.",
        "data": {"session": "2026-08-28", "return_pct": -10.36, "z_score": -3.69},
        "source": "Yahoo Finance via yfinance",
    }
    return DetectedEvent(**{**defaults, **overrides})


def test_the_prompt_leads_with_the_headline():
    question = research_question_for(_event(EventKind.PRICE_MOVE))
    assert question.startswith("NVDA fell 10.36% on 2026-08-28")


def test_the_prompt_carries_the_measured_values():
    """The analysts should get the exact numbers, not a paraphrase of them."""
    question = research_question_for(_event(EventKind.PRICE_MOVE))
    assert "return pct: -10.36" in question
    assert "z score: -3.69" in question


def test_the_prompt_ends_with_a_research_question_naming_the_symbol():
    question = research_question_for(_event(EventKind.PRICE_MOVE))
    assert question.rstrip().endswith(
        "What explains this move, and is there a tradeable signal in NVDA "
        "worth researching?"
    )


@pytest.mark.parametrize("kind", list(EventKind))
def test_every_event_kind_produces_a_usable_prompt(kind):
    """A new EventKind must not silently yield an empty or symbol-less prompt."""
    question = research_question_for(_event(kind))
    assert "NVDA" in question
    assert question.strip().endswith("?")
    assert len(question.splitlines()) > 3


def test_noisy_fields_are_left_out_of_the_prompt():
    """`lookback_sessions` restates the headline; the URL is not for the analyst."""
    event = _event(
        EventKind.FILING_PUBLISHED,
        data={"form": "8-K", "lookback_sessions": 20, "primary_document_url": "http://x"},
    )
    question = research_question_for(event)
    assert "form: 8-K" in question
    assert "lookback" not in question
    assert "http://x" not in question


def test_empty_and_null_values_are_skipped():
    event = _event(EventKind.EARNINGS_RELEASE, data={"eps_actual": 1.71, "surprise_pct": None, "items": []})
    question = research_question_for(event)
    assert "eps actual: 1.71" in question
    assert "surprise" not in question
    assert "items" not in question


def test_list_values_are_rendered_inline():
    event = _event(EventKind.FILING_PUBLISHED, data={"items": ["2.02", "9.01"]})
    assert "items: 2.02, 9.01" in research_question_for(event)


def test_the_job_runs_the_existing_full_flow():
    spec = job_spec_for(_event(EventKind.PRICE_MOVE))
    assert isinstance(spec, JobSpec)
    assert spec.workflow_kind is WorkflowKind.FULL
    # FULL jobs must carry no typed request; the JobSpec validator enforces it.
    assert spec.validation_request is None
    assert spec.research_request is None


def test_provenance_rides_in_params_without_a_schema_change():
    event = _event(EventKind.PRICE_MOVE)
    spec = job_spec_for(event)
    trigger = spec.params["trigger"]
    assert trigger["event_id"] == event.event_id
    assert trigger["kind"] == "price_move"
    assert trigger["severity"] == 0.6
    # Must survive the JSON round-trip through Redis and the sandbox env var.
    assert JobSpec.model_validate_json(spec.model_dump_json()).params == spec.params


def test_jobs_are_grouped_by_symbol():
    assert job_spec_for(_event(EventKind.PRICE_MOVE)).session_id == "event-detector:NVDA"
