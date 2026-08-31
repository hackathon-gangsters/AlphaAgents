"""Turn one detected event into a job the existing full flow can run.

The mapping is deterministic on purpose.  An LLM pass here would only rewrite
numbers the detector already measured exactly — losing precision, adding
latency, and putting a failure mode in front of every campaign — and the
Analyst Team orchestrator is already a model that reads the question and decides
which analysts it needs.  Interpretation is its job; this module's job is to
state the facts and ask.

The result is an ordinary ``JobSpec``: the same shape ``POST /jobs`` accepts,
with ``workflow_kind=FULL``.  Nothing downstream is detector-aware, so a
detector-born campaign runs, traces, and renders exactly like a typed one.
"""

from __future__ import annotations

from agent_runtime.constants import DETECTOR_SESSION_PREFIX
from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.models import JobSpec, WorkflowKind

# What to ask, per kind.  Each pairs the event's own headline (already a precise
# one-line statement) with the research question that event should provoke.
_QUESTIONS: dict[EventKind, str] = {
    EventKind.PRICE_MOVE: (
        "What explains this move, and is there a tradeable signal in {symbol} "
        "worth researching?"
    ),
    EventKind.VOLUME_SPIKE: (
        "What is driving the unusual participation in {symbol}, and does the "
        "pattern support a strategy worth researching?"
    ),
    EventKind.EARNINGS_RELEASE: (
        "How should this change the view on {symbol}, and is there a tradeable "
        "signal worth researching?"
    ),
    EventKind.FILING_PUBLISHED: (
        "What material information does this filing contain, and does it change "
        "the investment case for {symbol}?"
    ),
}

_FALLBACK_QUESTION = (
    "What does this imply for {symbol}, and is there a tradeable signal worth "
    "researching?"
)

# Measured values that repeat the headline or address the reader rather than the
# analyst; omitted so the fact block stays short and every line earns its place.
_SUPPRESSED_FACTS = frozenset({"lookback_sessions", "primary_document_url"})


def _fact_lines(event: DetectedEvent) -> list[str]:
    """Render the event's measured values as a compact, readable block."""
    lines = []
    for key, value in event.data.items():
        if key in _SUPPRESSED_FACTS or value is None or value == []:
            continue
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value)
        lines.append(f"- {key.replace('_', ' ')}: {value}")
    return lines


def research_question_for(event: DetectedEvent) -> str:
    """Compose the prompt a person would have typed for this event.

    The headline states what happened, the fact block gives the analysts the
    exact measured numbers, and the question sets the task.
    """
    question = _QUESTIONS.get(event.kind, _FALLBACK_QUESTION).format(symbol=event.symbol)
    parts = [
        event.headline,
        "",
        f"Detected automatically by the market-event monitor on "
        f"{event.observed_at.date().isoformat()} (source: {event.source}). "
        f"Measured values:",
        *_fact_lines(event),
        "",
        question,
    ]
    return "\n".join(parts)


def job_spec_for(event: DetectedEvent) -> JobSpec:
    """Build the full-flow job one detected event should start.

    Provenance rides in ``params["trigger"]``: ``JobSpec.params`` is already a
    free-form dict, so the complete event round-trips through Redis, into the
    sandbox, and back out of ``GET /jobs/{id}`` without any schema change.
    """
    return JobSpec(
        session_id=f"{DETECTOR_SESSION_PREFIX}:{event.symbol}",
        message=research_question_for(event),
        workflow_kind=WorkflowKind.FULL,
        params={"trigger": event.model_dump(mode="json")},
    )
