import pytest
from pydantic import ValidationError

from alpha_agents.api.schemas import (
    ArtifactData,
    ArtifactType,
    ChatResponse,
    DataExplorationPayload,
    RunStrategyRequest,
    StreamEvent,
    StreamEventType,
)


def test_chat_response_serialization():
    payload = DataExplorationPayload(
        message="Pulled 10 tech stocks over 252 trading days.",
        metrics=[{"label": "Companies", "value": "10"}],
        priceTrend=[{"label": "2015-01", "value": 42.5}],
        returnsDistribution=[{"label": "0%", "value": 120}],
        volatilitySeries=[{"label": "2015-01", "value": 0.18}],
        topMovers=[{"symbol": "AAPL", "returnPct": 55.3}],
    )
    dumped = payload.model_dump()
    assert dumped["message"] == "Pulled 10 tech stocks over 252 trading days."

    resp = ChatResponse(
        session_id="s1",
        message=dumped.pop("message"),
        data=ArtifactData(type=ArtifactType.DATA_EXPLORATION, payload=dumped),
    )
    d = resp.model_dump()
    assert d["data"]["type"] == "data_exploration"
    assert d["data"]["payload"]["priceTrend"][0]["label"] == "2015-01"
    assert d["data"]["payload"]["topMovers"][0]["returnPct"] == 55.3
    assert "message" not in d["data"]["payload"]

    resp_no_data = ChatResponse(session_id="s2", message="Hello.")
    assert resp_no_data.model_dump()["data"] is None


def test_strategy_plan_artifact_type():
    assert ArtifactType.STRATEGY_PLAN.value == "strategy_plan"
    artifact = ArtifactData(
        type=ArtifactType.STRATEGY_PLAN,
        payload={"status": "validated", "config": {}},
    )
    assert artifact.model_dump()["type"] == "strategy_plan"


def test_run_strategy_request_defaults():
    req = RunStrategyRequest(
        session_id="s1",
        entry_rule="buy",
        exit_rule="sell",
        generated_code="def generate_signals(data): pass",
        start_date="2015-01-01",
        end_date="2015-12-31",
        symbols=["AAPL"],
    )
    assert req.max_positions == 10
    assert req.fill_timing == "next_day_open"
    assert req.trading_fee_pct == 0.001


# ---------------------------------------------------------------------------
# StreamEventType / StreamEvent
# ---------------------------------------------------------------------------

_EXPECTED_EVENT_TYPES = {
    "INTENT": "intent",
    "TIMELINE": "timeline",
    "TOOL_START": "tool_start",
    "TOOL_END": "tool_end",
    "TEXT_DELTA": "text_delta",
    "ARTIFACT": "artifact",
    "DONE": "done",
    "ERROR": "error",
    "STAGE_START": "stage_start",
    "STAGE_END": "stage_end",
    "THINKING": "thinking",
}


def test_stream_event_type_values():
    for name, value in _EXPECTED_EVENT_TYPES.items():
        assert StreamEventType[name].value == value
    assert len(StreamEventType) == len(_EXPECTED_EVENT_TYPES)


@pytest.mark.parametrize(
    ("event_type", "payload"),
    [
        (StreamEventType.INTENT, "data_exploration"),
        (StreamEventType.TEXT_DELTA, "Hello "),
        (StreamEventType.DONE, "Final answer."),
        (StreamEventType.ERROR, "Something went wrong"),
        (StreamEventType.TIMELINE, '{"label":"Classify","content":"general"}'),
        (StreamEventType.TOOL_START, '{"tool":"run_backtest","args":{}}'),
        (StreamEventType.TOOL_END, '{"tool":"run_backtest","summary":"ok"}'),
        (StreamEventType.ARTIFACT, '{"type":"backtest","payload":{}}'),
    ],
)
def test_stream_event_construction(event_type, payload):
    event = StreamEvent(type=event_type, payload=payload)
    assert event.type == event_type
    assert event.payload == payload


def test_stream_event_serialization():
    event = StreamEvent(type=StreamEventType.DONE, payload="All done.")
    d = event.model_dump()
    assert d == {"type": "done", "payload": "All done."}


def test_stream_event_rejects_invalid_type():
    with pytest.raises(ValidationError):
        StreamEvent(type="not_a_real_type", payload="x")
