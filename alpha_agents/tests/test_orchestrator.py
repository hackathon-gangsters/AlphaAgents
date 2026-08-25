import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from alpha_agents.agent.constants import (
    MAX_ARTIFACT_INDEX_ENTRIES,
    RECENT_MESSAGES_KEEP,
    SUMMARIZE_THRESHOLD,
)
from alpha_agents.agent.models import SessionState
from alpha_agents.agent.orchestrator import ValidationTeamAgent
from alpha_agents.agent.prompts import CLASSIFICATION_PROMPT, INTENT_PROMPTS
from alpha_agents.agent.session import Session
from alpha_agents.agent.timeline import (
    build_llm_timeline_content,
    build_request_timeline_content,
)
from alpha_agents.agent.utils import (
    build_artifact_from_json,
    compact_backtest_context,
    compact_strategy_context,
    execute_tool,
    extract_narrative,
    get_tool_step_label,
    parse_fn_call,
    strip_think_tags,
    summarize_tool_result,
)
from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.api.schemas import (
    ArtifactData,
    ArtifactType,
    DataExplorationPayload,
    StreamEvent,
    StreamEventType,
)

_MOCK_PAYLOAD = DataExplorationPayload(
    message="Pulled 5 stocks.",
    metrics=[{"label": "Companies", "value": "5"}],
    priceTrend=[{"label": "2015-01", "value": 42.5}],
    returnsDistribution=[{"label": "0%", "value": 120}],
    volatilitySeries=[{"label": "2015-01", "value": 0.18}],
    topMovers=[{"symbol": "AAPL", "returnPct": 55.3}],
)

_MOCK_JSON = json.dumps(_MOCK_PAYLOAD.model_dump())
_MOCK_TOOL_ONLY_JSON = json.dumps(
    {
        "metrics": _MOCK_PAYLOAD.model_dump()["metrics"],
        "priceTrend": _MOCK_PAYLOAD.model_dump()["priceTrend"],
        "returnsDistribution": _MOCK_PAYLOAD.model_dump()["returnsDistribution"],
        "volatilitySeries": _MOCK_PAYLOAD.model_dump()["volatilitySeries"],
        "topMovers": _MOCK_PAYLOAD.model_dump()["topMovers"],
    }
)


class _MockResponse:
    def __init__(self, content: str, tool_calls: list[dict] | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls or []
        self.additional_kwargs: dict = {}


def test_strip_think_tags():
    assert strip_think_tags("<think>reasoning</think>Hello") == "Hello"
    assert strip_think_tags("stuff</think>\nHello") == "Hello"
    assert strip_think_tags("No tags here") == "No tags here"
    assert strip_think_tags("") == ""


def test_parse_fn_call():
    text = '<think>long reasoning</think>\nFN_CALL=True\nget_symbols(sector="Information Technology")'
    result = parse_fn_call(text)
    assert result is not None
    name, args = result
    assert name == "get_symbols"
    assert args == {"sector": "Information Technology"}

    # K2 sometimes uses positional names like func1
    text_func1 = 'FN_CALL=True\nfunc1(sector="Information Technology")'
    result2 = parse_fn_call(text_func1)
    assert result2 is not None
    assert result2[0] == "get_symbols"
    assert result2[1] == {"sector": "Information Technology"}

    assert parse_fn_call("Just some text, no call") is None
    assert parse_fn_call("FN_CALL=True\nunknown_func()") is None


def test_execute_tool():
    result = json.loads(execute_tool("get_available_filters", {}))
    assert "sectors" in result
    assert len(result["sectors"]) > 5


def test_execute_tool_returns_error_on_failure():
    result = json.loads(
        execute_tool(
            "plan_strategy",
            {
                "entry_rule": "test",
                "exit_rule": "test",
                "start_date": "2020-01-01",
                "end_date": "2024-12-31",
            },
        )
    )
    assert "error" in result
    assert "ValueError" in result["error"]


def test_extract_narrative():
    assert extract_narrative(_MOCK_JSON) == "Pulled 5 stocks."
    assert extract_narrative("Plain text response") == "Plain text response"
    assert extract_narrative("{invalid json") == "{invalid json"
    assert extract_narrative('{"no_message": 1}') == '{"no_message": 1}'


def test_build_artifact_from_json_with_model_and_defaults():
    result = build_artifact_from_json(
        _MOCK_TOOL_ONLY_JSON,
        ArtifactType.DATA_EXPLORATION,
        model=DataExplorationPayload,
        defaults={"message": ""},
        exclude_keys={"message"},
    )
    assert result is not None
    assert result.type == ArtifactType.DATA_EXPLORATION
    assert result.payload["topMovers"][0]["symbol"] == "AAPL"
    assert "message" not in result.payload


def test_build_artifact_from_json_without_model():
    raw = '{"runId": "run-123", "status": "completed"}'
    result = build_artifact_from_json(raw, ArtifactType.BACKTEST)
    assert result is not None
    assert result.type == ArtifactType.BACKTEST
    assert result.payload == {"runId": "run-123", "status": "completed"}


def test_build_artifact_from_json_invalid_json():
    assert build_artifact_from_json("{bad", ArtifactType.GENERAL) is None


def test_build_artifact_from_json_non_dict():
    assert build_artifact_from_json("[1, 2]", ArtifactType.GENERAL) is None


@pytest.mark.parametrize(
    ("intent", "artifact_type", "payload", "prompt", "response", "timeline_entry"),
    [
        (
            ArtifactType.DATA_EXPLORATION,
            ArtifactType.DATA_EXPLORATION,
            json.loads(_MOCK_TOOL_ONLY_JSON),
            "show me semiconductor trends",
            "Narrative analysis only.",
            {"label": "Retrieve Price Summary Response", "content": "summary"},
        ),
        (
            ArtifactType.BACKTEST,
            ArtifactType.BACKTEST,
            {"runId": "run-123", "status": "completed"},
            "run a backtest for AAPL",
            "Backtest finished successfully.",
            {"label": "Run Backtest Response", "content": '{"runId":"run-123"}'},
        ),
    ],
)
def test_chat_attaches_timeline_for_captured_artifacts(
    monkeypatch,
    intent,
    artifact_type,
    payload,
    prompt,
    response,
    timeline_entry,
):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent._sessions = {}
    agent.llm = object()
    pre_session = Session()
    pre_session.state.last_strategy_config = {
        "entry_rule": "test",
        "exit_rule": "test",
        "generated_code": "test",
    }
    agent._sessions[f"session-{intent.value}"] = pre_session
    captured = ArtifactData(
        type=artifact_type,
        payload=payload,
    )

    monkeypatch.setattr(
        ValidationTeamAgent,
        "_classify_intent",
        lambda self, _message, _session: intent,
    )
    monkeypatch.setattr(
        ValidationTeamAgent,
        "_agentic_loop",
        lambda self, _messages, _intent, _session: (
            response,
            captured,
            [timeline_entry],
        ),
    )

    result = agent.chat(f"session-{intent.value}", prompt)
    assert result.message == response
    assert result.data is not None
    assert result.data.type == artifact_type
    assert "validationTimeline" in result.data.payload
    assert result.data.payload["validationTimeline"][0]["label"] == "Classify User Intent"
    assert result.data.payload["validationTimeline"][0]["content"] == intent.value
    assert result.data.payload["validationTimeline"][1]["label"] == timeline_entry["label"]


def test_chat_does_not_parse_artifact_from_final_text(monkeypatch):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent._sessions = {}
    agent.llm = object()

    monkeypatch.setattr(
        ValidationTeamAgent,
        "_classify_intent",
        lambda self, _message, _session: ArtifactType.DATA_EXPLORATION,
    )
    monkeypatch.setattr(
        ValidationTeamAgent,
        "_agentic_loop",
        lambda self, _messages, _intent, _session: (
            _MOCK_JSON,
            None,
            [{"label": "Generate Final Analysis", "content": "model response"}],
        ),
    )

    result = agent.chat("session-2", "show me market leaders")
    assert result.data is None
    assert result.message == _MOCK_JSON


def test_build_messages():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    session.history.add_user_message("Hello")
    session.history.add_ai_message("Hi there")

    messages = agent._build_messages(
        ArtifactType.DATA_EXPLORATION, session, "Show tech stocks"
    )

    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == INTENT_PROMPTS[ArtifactType.DATA_EXPLORATION]
    assert messages[1] == {"role": "user", "content": "Hello"}
    assert messages[2] == {"role": "assistant", "content": "Hi there"}
    assert messages[3] == {"role": "user", "content": "Show tech stocks"}


def test_classification_prompt_prioritizes_post_backtest_analysis():
    assert "Priority disambiguation (important)" in CLASSIFICATION_PROMPT
    assert "ALWAYS classify as post_backtest_analysis" in CLASSIFICATION_PROMPT
    assert "Hard phrase override" in CLASSIFICATION_PROMPT
    assert '"post-backtest analysis"' in CLASSIFICATION_PROMPT
    assert (
        '"analyze this backtest and explain the drawdown drivers"'
        in CLASSIFICATION_PROMPT
    )
    assert (
        '"run the post-backtest analysis to validate if this strategy is real or overfit"'
        in CLASSIFICATION_PROMPT
    )


def test_redirect_intent_backtest_to_strategy_plan_when_no_strategy():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    result = agent._redirect_intent(ArtifactType.BACKTEST, session)
    assert result == ArtifactType.STRATEGY_PLAN


def test_redirect_intent_keeps_backtest_when_strategy_exists():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    session.state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "generated_code": "def generate_signals(data): pass",
    }
    result = agent._redirect_intent(ArtifactType.BACKTEST, session)
    assert result == ArtifactType.BACKTEST


def test_redirect_intent_does_not_affect_other_intents():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    for intent in (
        ArtifactType.DATA_EXPLORATION,
        ArtifactType.STRATEGY_PLAN,
        ArtifactType.GENERAL,
    ):
        assert agent._redirect_intent(intent, session) == intent


def test_redirect_post_backtest_to_strategy_plan_when_no_session_state():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    result = agent._redirect_intent(ArtifactType.POST_BACKTEST_ANALYSIS, session)
    assert result == ArtifactType.STRATEGY_PLAN


def test_redirect_post_backtest_to_backtest_when_strategy_exists():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    session.state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "generated_code": "def generate_signals(data): pass",
    }
    result = agent._redirect_intent(ArtifactType.POST_BACKTEST_ANALYSIS, session)
    assert result == ArtifactType.BACKTEST


def test_redirect_post_backtest_keeps_when_store_exists():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    session.state.analysis_store = AnalysisStore()
    result = agent._redirect_intent(ArtifactType.POST_BACKTEST_ANALYSIS, session)
    assert result == ArtifactType.POST_BACKTEST_ANALYSIS


def test_chat_post_backtest_analysis_delegates_to_pipeline(monkeypatch):
    """Sync chat with POST_BACKTEST_ANALYSIS intent delegates to pipeline."""
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = MagicMock()

    session = Session()
    store = AnalysisStore()
    session.state.analysis_store = store

    mock_run = AsyncMock(return_value="Pipeline narrative output")

    with patch(
        "alpha_agents.agent.orchestrator.AnalysisPipelineOrchestrator"
    ) as MockPipeline:
        instance = MockPipeline.return_value
        instance.run = mock_run
        instance.build_payload.return_value = {"blocks": [], "artifacts_index": []}

        result = agent._chat_post_backtest_analysis(
            session, "is this overfit?", ArtifactType.POST_BACKTEST_ANALYSIS
        )

    MockPipeline.assert_called_once()
    assert result.intent == ArtifactType.POST_BACKTEST_ANALYSIS
    assert result.data is not None
    assert result.data.type == ArtifactType.POST_BACKTEST_ANALYSIS
    assert result.message == "Pipeline narrative output"
    assert len(session.history.messages) == 2


@pytest.mark.asyncio
async def test_chat_stream_post_backtest_analysis_delegates_to_pipeline(monkeypatch):
    """Streaming chat with POST_BACKTEST_ANALYSIS yields pipeline events + artifact."""
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = MagicMock()
    agent._sessions = {}
    agent._current_session = None

    session = Session()
    store = AnalysisStore()
    session.state.analysis_store = store
    agent._sessions["test-sid"] = session

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.ValidationTeamAgent._aclassify_intent",
        AsyncMock(return_value=ArtifactType.POST_BACKTEST_ANALYSIS),
    )

    mock_run = AsyncMock(return_value="Stream narrative")

    with patch(
        "alpha_agents.agent.orchestrator.AnalysisPipelineOrchestrator"
    ) as MockPipeline:
        instance = MockPipeline.return_value
        instance.run = mock_run
        instance.build_payload.return_value = {"blocks": [], "artifacts_index": []}

        events = []
        async for event in agent.chat_stream("test-sid", "explain the drawdowns"):
            events.append(event)

    event_types = [e.type for e in events]
    assert StreamEventType.INTENT in event_types
    assert StreamEventType.ARTIFACT in event_types
    assert StreamEventType.DONE in event_types
    done_event = next(e for e in events if e.type == StreamEventType.DONE)
    assert done_event.payload == "Stream narrative"


def test_chat_post_backtest_analysis_records_history():
    """After pipeline runs, message and narrative are added to session history."""
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = MagicMock()

    session = Session()
    session.state.analysis_store = AnalysisStore()

    with patch(
        "alpha_agents.agent.orchestrator.AnalysisPipelineOrchestrator"
    ) as MockPipeline:
        instance = MockPipeline.return_value
        instance.run = AsyncMock(return_value="Narrative text")
        instance.build_payload.return_value = {"blocks": []}

        agent._chat_post_backtest_analysis(
            session, "cost analysis?", ArtifactType.POST_BACKTEST_ANALYSIS
        )

    messages = session.history.messages
    assert len(messages) == 2
    assert isinstance(messages[0], HumanMessage)
    assert "cost analysis?" in messages[0].content
    assert isinstance(messages[1], AIMessage)
    assert "Narrative text" in messages[1].content


def test_build_messages_includes_active_context():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    session.state.last_backtest_summary = {
        "Total Return": "+23.4%",
        "Sharpe Ratio": "1.20",
        "Max Drawdown": "-15.1%",
        "Trades": "47",
    }
    session.state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "symbol_count": 10,
        "start_date": "2020-01-01",
        "end_date": "2024-12-31",
    }

    messages = agent._build_messages(ArtifactType.BACKTEST, session, "run it again")

    system_content = messages[0]["content"]
    assert "Active Session Context" in system_content
    assert "+23.4% return" in system_content
    assert "SMA(20) > SMA(50)" in system_content


def test_build_messages_no_context_on_fresh_session():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    messages = agent._build_messages(ArtifactType.GENERAL, session, "hello")
    assert messages[0]["content"] == INTENT_PROMPTS[ArtifactType.GENERAL]


def test_build_request_timeline_content_prefers_raw_model_output():
    raw = "</think>\nFN_CALL=True\nget_price_summary(sector='Information Technology')"
    args = {"sector": "Information Technology"}
    assert build_request_timeline_content(raw, args) == raw

    assert build_request_timeline_content("   ", args) == json.dumps(
        args, ensure_ascii=True
    )


def test_build_llm_timeline_content_prefers_raw_model_output():
    raw = "</think>\nFinal answer from model"
    assert build_llm_timeline_content(raw, "fallback") == raw
    assert build_llm_timeline_content("  ", "fallback") == "fallback"


@pytest.mark.parametrize(
    ("tool_name", "expected_label"),
    [
        ("get_available_filters", "Discover Available Filters"),
        ("get_symbols", "Resolve Matching Symbols"),
        ("get_price_summary", "Retrieve Price Summary"),
        ("run_backtest", "Run Backtest"),
        ("get_schema", "Inspect Analysis Store"),
        ("execute_python_code", "Run Analysis Code"),
        ("plot", "Create Visualization"),
        ("unknown_tool", "Execute Tool Step"),
    ],
)
def test_get_tool_step_label(tool_name: str, expected_label: str):
    assert get_tool_step_label(tool_name) == expected_label


def test_agentic_loop_enforces_price_summary_for_data_exploration(monkeypatch):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = object()

    responses = iter(
        [
            _MockResponse("Initial narrative without tool call"),
            _MockResponse(
                "",
                [
                    {
                        "id": "tc1",
                        "name": "get_price_summary",
                        "args": {"sector": "Information Technology"},
                    }
                ],
            ),
            _MockResponse("Final narrative"),
        ]
    )
    seen_last_user_message: list[str] = []

    def fake_invoke(*_args, **kwargs):
        messages = kwargs.get("messages") or _args[1]
        for msg in reversed(messages):
            if msg.get("role") == "user":
                seen_last_user_message.append(str(msg.get("content", "")))
                break
        return next(responses)

    tool_calls: list[str] = []

    def fake_execute(tool_name: str, _tool_args: dict) -> str:
        tool_calls.append(tool_name)
        return _MOCK_TOOL_ONLY_JSON

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.invoke_with_rate_limit", fake_invoke
    )
    monkeypatch.setattr("alpha_agents.agent.orchestrator.execute_tool", fake_execute)

    final_text, artifact, timeline = agent._agentic_loop(
        [{"role": "system", "content": "x"}, {"role": "user", "content": "show tech"}],
        ArtifactType.DATA_EXPLORATION,
        Session(),
    )

    assert tool_calls == ["get_price_summary"]
    assert artifact is not None
    assert final_text == "Final narrative"
    assert any(item["label"] == "Enforce Price Summary Call" for item in timeline)
    assert any(
        "must call get_price_summary before giving the final answer" in text.lower()
        for text in seen_last_user_message
    )


def test_agentic_loop_does_not_enforce_price_summary_for_general(monkeypatch):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = object()

    def fake_invoke(*_args, **_kwargs):
        return _MockResponse("General reply")

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.invoke_with_rate_limit", fake_invoke
    )

    final_text, artifact, timeline = agent._agentic_loop(
        [{"role": "system", "content": "x"}, {"role": "user", "content": "hello"}],
        ArtifactType.GENERAL,
        Session(),
    )

    assert final_text == "General reply"
    assert artifact is None
    assert not any(item["label"] == "Enforce Price Summary Call" for item in timeline)


_MOCK_PLAN_STRATEGY_JSON = json.dumps(
    {
        "status": "validated",
        "config": {
            "universe": ["AAPL", "MSFT"],
            "startDate": "2015-01-01",
            "endDate": "2015-12-31",
            "entryRule": "SMA(20) > SMA(50)",
            "exitRule": "SMA(20) < SMA(50)",
            "maxPositions": 10,
            "fillTiming": "next_day_open",
            "tradingFeePct": 0.001,
            "symbolCount": 2,
        },
        "generatedCode": "def generate_signals(data): pass",
        "preview": "Strategy validated.",
    }
)

_MOCK_BACKTEST_JSON = json.dumps(
    {
        "metrics": [{"label": "Total Return", "value": "+12.5%"}],
        "equityCurve": [{"label": "2015-01", "value": 100.0}],
        "drawdownSeries": [{"label": "2015-01", "value": 0.0}],
        "trades": [],
        "strategyConfig": {
            "universe": "2 stocks",
            "startDate": "2015-01-01",
            "endDate": "2015-12-31",
            "entryRule": "SMA(20) > SMA(50)",
            "exitRule": "SMA(20) < SMA(50)",
            "positionSizing": "equal_weight",
            "maxPositions": 10,
            "fillTiming": "next_day_open",
            "tradingFeePct": 0.001,
        },
        "explanation": ["Entry: SMA(20) > SMA(50)"],
    }
)


def test_agentic_loop_captures_strategy_plan_artifact(monkeypatch):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = object()

    responses = iter(
        [
            _MockResponse(
                "",
                [
                    {
                        "id": "tc1",
                        "name": "plan_strategy",
                        "args": {
                            "entry_rule": "SMA(20) > SMA(50)",
                            "exit_rule": "SMA(20) < SMA(50)",
                            "start_date": "2015-01-01",
                            "end_date": "2015-12-31",
                            "sector": "Information Technology",
                        },
                    }
                ],
            ),
            _MockResponse("Strategy ready for review."),
        ]
    )

    def fake_invoke(*_args, **_kwargs):
        return next(responses)

    def fake_execute(tool_name: str, _tool_args: dict) -> str:
        return _MOCK_PLAN_STRATEGY_JSON

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.invoke_with_rate_limit", fake_invoke
    )
    monkeypatch.setattr("alpha_agents.agent.orchestrator.execute_tool", fake_execute)

    final_text, artifact, timeline = agent._agentic_loop(
        [
            {"role": "system", "content": "x"},
            {"role": "user", "content": "create a moving average strategy"},
        ],
        ArtifactType.STRATEGY_PLAN,
        Session(),
    )

    assert artifact is not None
    assert artifact.type == ArtifactType.STRATEGY_PLAN
    assert artifact.payload["status"] == "validated"
    assert "generatedCode" in artifact.payload
    assert artifact.payload["config"]["entryRule"] == "SMA(20) > SMA(50)"


def test_agentic_loop_captures_backtest_artifact(monkeypatch):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent.llm = object()

    responses = iter(
        [
            _MockResponse(
                "",
                [
                    {
                        "id": "tc1",
                        "name": "run_backtest",
                        "args": {
                            "entry_rule": "SMA(20) > SMA(50)",
                            "exit_rule": "SMA(20) < SMA(50)",
                            "generated_code": "def generate_signals(data): pass",
                            "start_date": "2015-01-01",
                            "end_date": "2015-12-31",
                            "symbols": ["AAPL", "MSFT"],
                        },
                    }
                ],
            ),
            _MockResponse("Backtest complete."),
        ]
    )

    def fake_invoke(*_args, **_kwargs):
        return next(responses)

    def fake_execute(tool_name: str, _tool_args: dict) -> str:
        return _MOCK_BACKTEST_JSON

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.invoke_with_rate_limit", fake_invoke
    )
    monkeypatch.setattr("alpha_agents.agent.orchestrator.execute_tool", fake_execute)

    final_text, artifact, timeline = agent._agentic_loop(
        [
            {"role": "system", "content": "x"},
            {"role": "user", "content": "run the backtest"},
        ],
        ArtifactType.BACKTEST,
        Session(),
    )

    assert artifact is not None
    assert artifact.type == ArtifactType.BACKTEST
    assert "metrics" in artifact.payload
    assert "equityCurve" in artifact.payload
    assert "trades" in artifact.payload


# ---------------------------------------------------------------------------
# _process_tool_result
# ---------------------------------------------------------------------------


def test_process_tool_result_data_exploration():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    result, artifact = agent._process_tool_result(
        "get_price_summary",
        _MOCK_TOOL_ONLY_JSON,
        ArtifactType.DATA_EXPLORATION,
        None,
    )
    assert artifact is not None
    assert artifact.type == ArtifactType.DATA_EXPLORATION
    assert "message" not in artifact.payload
    parsed = json.loads(result)
    assert isinstance(parsed, dict)


def test_process_tool_result_strategy_plan():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    result, artifact = agent._process_tool_result(
        "plan_strategy",
        _MOCK_PLAN_STRATEGY_JSON,
        ArtifactType.STRATEGY_PLAN,
        None,
    )
    assert artifact is not None
    assert artifact.type == ArtifactType.STRATEGY_PLAN
    assert artifact.payload["generatedCode"] == "def generate_signals(data): pass"
    compacted = json.loads(result)
    assert "generatedCode" not in compacted
    assert compacted["config"]["entryRule"] == "SMA(20) > SMA(50)"
    assert compacted["codePreview"] == "def generate_signals(data): pass"


def test_process_tool_result_backtest():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    result, artifact = agent._process_tool_result(
        "run_backtest",
        _MOCK_BACKTEST_JSON,
        ArtifactType.BACKTEST,
        None,
    )
    assert artifact is not None
    assert artifact.type == ArtifactType.BACKTEST
    assert "equityCurve" in artifact.payload
    assert "trades" in artifact.payload
    compacted = json.loads(result)
    assert "equityCurve" not in compacted
    assert "drawdownSeries" not in compacted
    assert "trades" not in compacted
    assert compacted["metrics"] == [{"label": "Total Return", "value": "+12.5%"}]
    assert compacted["tradeCount"] == 0
    assert compacted["equityCurvePoints"] == 1


def test_process_tool_result_no_match():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    result, artifact = agent._process_tool_result(
        "get_symbols",
        '{"symbols": ["AAPL"]}',
        ArtifactType.DATA_EXPLORATION,
        None,
    )
    assert artifact is None
    assert result == '{"symbols": ["AAPL"]}'


# ---------------------------------------------------------------------------
# chat_stream (async)
# ---------------------------------------------------------------------------
class _MockChunk:
    """Mimics AIMessageChunk for streaming accumulation."""

    def __init__(self, content: str = "", tool_calls: list[dict] | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls or []
        self.additional_kwargs: dict = {}

    def __add__(self, other: "_MockChunk") -> "_MockChunk":
        return _MockChunk(
            content=self.content + other.content,
            tool_calls=self.tool_calls + other.tool_calls,
        )


async def _collect_events(agent, session_id, message):
    events: list[StreamEvent] = []
    async for event in agent.chat_stream(session_id, message):
        events.append(event)
    return events


def _make_agent_no_init():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent._sessions = {}
    agent.llm = object()
    return agent


@pytest.mark.asyncio
async def test_chat_stream_general_reply(monkeypatch):
    agent = _make_agent_no_init()

    async def fake_classify(self, _msg, _sess):
        return ArtifactType.GENERAL

    monkeypatch.setattr(ValidationTeamAgent, "_aclassify_intent", fake_classify)

    async def fake_astream(*_args, **_kwargs):
        yield _MockChunk(content="Hello world")

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.astream_with_rate_limit",
        fake_astream,
    )

    events = await _collect_events(agent, "s1", "hello")
    types = [e.type for e in events]

    assert types[0] == StreamEventType.INTENT
    assert events[0].payload == "general"
    assert types[1] == StreamEventType.TIMELINE
    assert StreamEventType.TEXT_DELTA in types
    assert types[-1] == StreamEventType.DONE
    assert events[-1].payload == "Hello world"
    assert StreamEventType.ARTIFACT not in types


@pytest.mark.asyncio
async def test_chat_stream_tool_call_flow(monkeypatch):
    agent = _make_agent_no_init()

    async def fake_classify(self, _msg, _sess):
        return ArtifactType.DATA_EXPLORATION

    monkeypatch.setattr(ValidationTeamAgent, "_aclassify_intent", fake_classify)

    call_count = 0

    async def fake_astream(*_args, **_kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield _MockChunk(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "get_price_summary",
                        "args": {"sector": "Technology"},
                    }
                ],
            )
        else:
            yield _MockChunk(content="Analysis complete.")

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.astream_with_rate_limit",
        fake_astream,
    )
    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.execute_tool",
        lambda name, args: _MOCK_TOOL_ONLY_JSON,
    )

    events = await _collect_events(agent, "s2", "show tech stocks")
    types = [e.type for e in events]

    assert StreamEventType.INTENT in types
    assert StreamEventType.TOOL_START in types
    assert StreamEventType.TOOL_END in types
    assert StreamEventType.ARTIFACT in types
    assert types[-1] == StreamEventType.DONE

    tool_start = next(e for e in events if e.type == StreamEventType.TOOL_START)
    parsed = json.loads(tool_start.payload)
    assert parsed["tool"] == "get_price_summary"


@pytest.mark.asyncio
async def test_chat_stream_fn_call_flow(monkeypatch):
    agent = _make_agent_no_init()

    async def fake_classify(self, _msg, _sess):
        return ArtifactType.STRATEGY_PLAN

    monkeypatch.setattr(ValidationTeamAgent, "_aclassify_intent", fake_classify)

    call_count = 0

    async def fake_astream(*_args, **_kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield _MockChunk(
                content='FN_CALL=True\nplan_strategy(entry_rule="SMA(20)>SMA(50)", '
                'exit_rule="SMA(20)<SMA(50)", start_date="2015-01-01", '
                'end_date="2015-12-31", sector="Technology")'
            )
        else:
            yield _MockChunk(content="Strategy ready.")

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.astream_with_rate_limit",
        fake_astream,
    )
    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.execute_tool",
        lambda name, args: _MOCK_PLAN_STRATEGY_JSON,
    )

    events = await _collect_events(agent, "s3", "plan a strategy")
    types = [e.type for e in events]

    assert StreamEventType.TOOL_START in types
    assert StreamEventType.TOOL_END in types
    assert StreamEventType.ARTIFACT in types
    assert types[-1] == StreamEventType.DONE

    tool_start = next(e for e in events if e.type == StreamEventType.TOOL_START)
    parsed = json.loads(tool_start.payload)
    assert parsed["tool"] == "plan_strategy"


@pytest.mark.asyncio
async def test_chat_stream_error_yields_error_event(monkeypatch):
    agent = _make_agent_no_init()

    async def fake_classify(self, _msg, _sess):
        raise RuntimeError("boom")

    monkeypatch.setattr(ValidationTeamAgent, "_aclassify_intent", fake_classify)

    events = await _collect_events(agent, "s4", "fail")
    assert len(events) == 1
    assert events[0].type == StreamEventType.ERROR
    assert "boom" in events[0].payload


@pytest.mark.asyncio
async def test_chat_stream_enforces_price_summary(monkeypatch):
    agent = _make_agent_no_init()

    async def fake_classify(self, _msg, _sess):
        return ArtifactType.DATA_EXPLORATION

    monkeypatch.setattr(ValidationTeamAgent, "_aclassify_intent", fake_classify)

    call_count = 0

    async def fake_astream(*_args, **_kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield _MockChunk(content="Here are the trends")
        elif call_count == 2:
            yield _MockChunk(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "get_price_summary",
                        "args": {"sector": "Technology"},
                    }
                ],
            )
        else:
            yield _MockChunk(content="Final analysis.")

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.astream_with_rate_limit",
        fake_astream,
    )
    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.execute_tool",
        lambda name, args: _MOCK_TOOL_ONLY_JSON,
    )

    events = await _collect_events(agent, "s5", "show tech")
    types = [e.type for e in events]
    payloads = [e.payload for e in events]

    assert StreamEventType.TIMELINE in types
    assert any("Enforce Price Summary" in p for p in payloads)
    assert types[-1] == StreamEventType.DONE


# ---------------------------------------------------------------------------
# SessionState model
# ---------------------------------------------------------------------------


def test_session_state_add_artifact():
    state = SessionState()
    state.add_artifact(ArtifactType.STRATEGY_PLAN, "MA crossover, 10 stocks")
    assert len(state.artifact_index) == 1
    assert state.artifact_index[0].id == 1
    assert state.artifact_index[0].type == "strategy_plan"
    assert state.artifact_index[0].label == "MA crossover, 10 stocks"

    state.add_artifact(ArtifactType.BACKTEST, "+12.5% return")
    assert len(state.artifact_index) == 2
    assert state.artifact_index[1].id == 2


def test_session_state_add_artifact_truncates_at_max():
    state = SessionState()
    for i in range(MAX_ARTIFACT_INDEX_ENTRIES + 10):
        state.add_artifact(ArtifactType.GENERAL, f"artifact {i}")
    assert len(state.artifact_index) == MAX_ARTIFACT_INDEX_ENTRIES
    assert state.artifact_index[0].label == "artifact 10"


def test_session_state_add_artifact_truncates_long_labels():
    state = SessionState()
    state.add_artifact(ArtifactType.GENERAL, "x" * 200)
    assert len(state.artifact_index[0].label) == 120


def test_format_active_context_empty():
    state = SessionState()
    assert state.format_active_context() == ""


def test_format_active_context_exploration_only():
    state = SessionState()
    state.last_exploration_summary = {
        "metrics_count": 5,
        "top_movers": [
            {"symbol": "AAPL", "return": 55.3},
            {"symbol": "MSFT", "return": 42.1},
        ],
    }
    result = state.format_active_context()
    assert "Active Session Context" in result
    assert "5 metrics" in result
    assert "AAPL" in result
    assert "MSFT" in result


def test_format_active_context_strategy_only():
    state = SessionState()
    state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "symbol_count": 10,
        "start_date": "2020-01-01",
        "end_date": "2024-12-31",
    }
    result = state.format_active_context()
    assert "SMA(20) > SMA(50)" in result
    assert "10 stocks" in result
    assert "2020-01-01" in result


def test_format_active_context_backtest_only():
    state = SessionState()
    state.last_backtest_summary = {
        "Total Return": "+23.4%",
        "Sharpe Ratio": "1.20",
        "Max Drawdown": "-15.1%",
        "Trades": "47",
    }
    result = state.format_active_context()
    assert "+23.4% return" in result
    assert "1.20 Sharpe" in result
    assert "-15.1% max DD" in result
    assert "47 trades" in result


def test_format_active_context_all_fields():
    state = SessionState()
    state.last_exploration_summary = {
        "metrics_count": 3,
        "top_movers": [{"symbol": "NVDA", "return": 80.0}],
    }
    state.last_strategy_config = {
        "entry_rule": "RSI < 30",
        "exit_rule": "RSI > 70",
        "symbol_count": 5,
        "start_date": "2020-01-01",
        "end_date": "2024-12-31",
    }
    state.last_backtest_summary = {
        "Total Return": "+10.0%",
        "Sharpe Ratio": "0.80",
        "Max Drawdown": "-8.0%",
        "Trades": "20",
    }
    state.add_artifact(ArtifactType.DATA_EXPLORATION, "exploration")
    state.add_artifact(ArtifactType.STRATEGY_PLAN, "strategy")
    state.add_artifact(ArtifactType.BACKTEST, "backtest")

    result = state.format_active_context()
    assert "Active Session Context" in result
    assert "3 metrics" in result
    assert "RSI < 30" in result
    assert "+10.0% return" in result
    assert "Total artifacts produced this session: 3" in result


# ---------------------------------------------------------------------------
# _record_artifact_in_state
# ---------------------------------------------------------------------------


def test_record_artifact_strategy_plan():
    session = Session()
    artifact = ArtifactData(
        type=ArtifactType.STRATEGY_PLAN,
        payload=json.loads(_MOCK_PLAN_STRATEGY_JSON),
    )
    session.record_artifact(artifact)

    cfg = session.state.last_strategy_config
    assert cfg is not None
    assert cfg["entry_rule"] == "SMA(20) > SMA(50)"
    assert cfg["exit_rule"] == "SMA(20) < SMA(50)"
    assert cfg["symbol_count"] == 2
    assert cfg["start_date"] == "2015-01-01"
    assert cfg["generated_code"] == "def generate_signals(data): pass"
    assert len(session.state.artifact_index) == 1
    assert session.state.artifact_index[0].type == "strategy_plan"


def test_record_artifact_backtest():
    session = Session()
    artifact = ArtifactData(
        type=ArtifactType.BACKTEST,
        payload=json.loads(_MOCK_BACKTEST_JSON),
    )
    session.record_artifact(artifact)

    summary = session.state.last_backtest_summary
    assert summary is not None
    assert summary["Total Return"] == "+12.5%"
    assert len(session.state.artifact_index) == 1
    assert session.state.artifact_index[0].type == "backtest"
    assert "+12.5% return" in session.state.artifact_index[0].label


def test_record_artifact_data_exploration():
    session = Session()
    payload = json.loads(_MOCK_TOOL_ONLY_JSON)
    artifact = ArtifactData(
        type=ArtifactType.DATA_EXPLORATION,
        payload=payload,
    )
    session.record_artifact(artifact)

    exp = session.state.last_exploration_summary
    assert exp is not None
    assert exp["metrics_count"] == 1
    assert len(exp["top_movers"]) == 1
    assert exp["top_movers"][0]["symbol"] == "AAPL"
    assert len(session.state.artifact_index) == 1
    assert session.state.artifact_index[0].type == "data_exploration"


def test_record_artifact_unknown_type_does_nothing():
    session = Session()
    artifact = ArtifactData(
        type=ArtifactType.GENERAL,
        payload={"some": "data"},
    )
    session.record_artifact(artifact)

    assert session.state.last_strategy_config is None
    assert session.state.last_backtest_summary is None
    assert session.state.last_exploration_summary is None
    assert len(session.state.artifact_index) == 0


# ---------------------------------------------------------------------------
# Integration: chat() updates session state
# ---------------------------------------------------------------------------


def test_chat_records_strategy_plan_in_state(monkeypatch):
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    agent._sessions = {}
    agent.llm = object()

    captured = ArtifactData(
        type=ArtifactType.STRATEGY_PLAN,
        payload=json.loads(_MOCK_PLAN_STRATEGY_JSON),
    )

    monkeypatch.setattr(
        ValidationTeamAgent,
        "_classify_intent",
        lambda self, _msg, _sess: ArtifactType.STRATEGY_PLAN,
    )
    monkeypatch.setattr(
        ValidationTeamAgent,
        "_agentic_loop",
        lambda self, _messages, _intent, _session: (
            "Strategy ready.",
            captured,
            [{"label": "Plan Strategy Response", "content": "ok"}],
        ),
    )

    result = agent.chat("state-test-1", "plan a strategy")
    assert result.data is not None

    session = agent._sessions["state-test-1"]
    assert session.state.last_strategy_config is not None
    assert session.state.last_strategy_config["entry_rule"] == "SMA(20) > SMA(50)"
    assert len(session.state.artifact_index) == 1


# ---------------------------------------------------------------------------
# Integration: chat_stream() updates session state
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chat_stream_records_backtest_in_state(monkeypatch):
    agent = _make_agent_no_init()
    pre_session = Session()
    pre_session.state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "generated_code": "def generate_signals(data): pass",
    }
    agent._sessions["state-stream-1"] = pre_session

    async def fake_classify(self, _msg, _sess):
        return ArtifactType.BACKTEST

    monkeypatch.setattr(ValidationTeamAgent, "_aclassify_intent", fake_classify)

    call_count = 0

    async def fake_astream(*_args, **_kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield _MockChunk(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "run_backtest",
                        "args": {
                            "entry_rule": "SMA(20) > SMA(50)",
                            "exit_rule": "SMA(20) < SMA(50)",
                            "generated_code": "def generate_signals(data): pass",
                            "start_date": "2015-01-01",
                            "end_date": "2015-12-31",
                            "symbols": ["AAPL", "MSFT"],
                        },
                    }
                ],
            )
        else:
            yield _MockChunk(content="Backtest done.")

    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.astream_with_rate_limit",
        fake_astream,
    )
    monkeypatch.setattr(
        "alpha_agents.agent.orchestrator.execute_tool",
        lambda name, args: _MOCK_BACKTEST_JSON,
    )

    events = await _collect_events(agent, "state-stream-1", "run it")
    assert events[-1].type == StreamEventType.DONE

    session = agent._sessions["state-stream-1"]
    assert session.state.last_backtest_summary is not None
    assert session.state.last_backtest_summary["Total Return"] == "+12.5%"
    assert len(session.state.artifact_index) == 1
    assert session.state.artifact_index[0].type == "backtest"


def test_compact_backtest_context():
    payload = json.loads(_MOCK_BACKTEST_JSON)
    compacted = compact_backtest_context(payload)
    assert compacted["metrics"] == payload["metrics"]
    assert compacted["tradeCount"] == 0
    assert compacted["equityCurvePoints"] == 1
    assert compacted["strategyConfig"] == payload["strategyConfig"]
    assert compacted["explanation"] == payload["explanation"]
    assert "equityCurve" not in compacted
    assert "drawdownSeries" not in compacted
    assert "trades" not in compacted


def test_compact_strategy_context():
    payload = json.loads(_MOCK_PLAN_STRATEGY_JSON)
    compacted = compact_strategy_context(payload)
    assert compacted["status"] == "validated"
    assert compacted["config"]["entryRule"] == "SMA(20) > SMA(50)"
    assert compacted["preview"] == "Strategy validated."
    assert compacted["codePreview"] == "def generate_signals(data): pass"
    assert "generatedCode" not in compacted


# ---------------------------------------------------------------------------
# summarize_tool_result
# ---------------------------------------------------------------------------


def test_summarize_tool_result_get_price_summary():
    result = summarize_tool_result("get_price_summary", _MOCK_TOOL_ONLY_JSON)
    parsed = json.loads(result)
    assert parsed["metricsCount"] == 1
    assert parsed["pricePoints"] == 1
    assert parsed["topMovers"] == 1


def test_summarize_tool_result_run_backtest():
    result = summarize_tool_result("run_backtest", _MOCK_BACKTEST_JSON)
    parsed = json.loads(result)
    assert parsed["metrics"] == [{"label": "Total Return", "value": "+12.5%"}]
    assert parsed["tradeCount"] == 0
    assert parsed["equityCurvePoints"] == 1
    assert "equityCurve" not in parsed
    assert "trades" not in parsed


def test_summarize_tool_result_plan_strategy():
    result = summarize_tool_result("plan_strategy", _MOCK_PLAN_STRATEGY_JSON)
    parsed = json.loads(result)
    assert parsed["status"] == "validated"
    assert parsed["config"]["entryRule"] == "SMA(20) > SMA(50)"
    assert parsed["codePreview"] == "def generate_signals(data): pass"
    assert "generatedCode" not in parsed


def test_summarize_tool_result_unknown_tool_short():
    short = '{"symbols": ["AAPL"]}'
    assert summarize_tool_result("get_symbols", short) == short


def test_summarize_tool_result_unknown_tool_truncates_long():
    long_result = "x" * 1000
    summary = summarize_tool_result("get_symbols", long_result)
    assert summary.endswith("... [truncated]")
    assert len(summary) < 1000


def test_summarize_tool_result_invalid_json():
    assert summarize_tool_result("get_price_summary", "{bad") == "{bad"
    assert summarize_tool_result("run_backtest", "{bad") == "{bad"
    assert summarize_tool_result("plan_strategy", "{bad") == "{bad"


# ---------------------------------------------------------------------------
# _apply_session_defaults
# ---------------------------------------------------------------------------


def test_apply_session_defaults_fills_missing_code():
    session = Session()
    session.state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "generated_code": "def generate_signals(data): pass",
    }
    args: dict = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "symbols": ["AAPL"],
        "start_date": "2020-01-01",
        "end_date": "2024-12-31",
    }
    session.apply_tool_defaults("run_backtest", args)
    assert args["generated_code"] == "def generate_signals(data): pass"


def test_apply_session_defaults_fills_missing_rules():
    session = Session()
    session.state.last_strategy_config = {
        "entry_rule": "SMA(20) > SMA(50)",
        "exit_rule": "SMA(20) < SMA(50)",
        "generated_code": "def generate_signals(data): pass",
    }
    args: dict = {
        "symbols": ["AAPL"],
        "start_date": "2020-01-01",
        "end_date": "2024-12-31",
    }
    session.apply_tool_defaults("run_backtest", args)
    assert args["entry_rule"] == "SMA(20) > SMA(50)"
    assert args["exit_rule"] == "SMA(20) < SMA(50)"
    assert args["generated_code"] == "def generate_signals(data): pass"


def test_apply_session_defaults_preserves_explicit_values():
    session = Session()
    session.state.last_strategy_config = {
        "entry_rule": "old rule",
        "exit_rule": "old exit",
        "generated_code": "old code",
    }
    args: dict = {
        "entry_rule": "new rule",
        "exit_rule": "new exit",
        "generated_code": "new code",
    }
    session.apply_tool_defaults("run_backtest", args)
    assert args["entry_rule"] == "new rule"
    assert args["exit_rule"] == "new exit"
    assert args["generated_code"] == "new code"


def test_apply_session_defaults_ignores_non_backtest():
    session = Session()
    session.state.last_strategy_config = {
        "generated_code": "def generate_signals(data): pass",
    }
    args: dict = {"sector": "Technology"}
    session.apply_tool_defaults("get_symbols", args)
    assert "generated_code" not in args


def test_apply_session_defaults_no_state():
    session = Session()
    args: dict = {"entry_rule": "test", "exit_rule": "test"}
    session.apply_tool_defaults("run_backtest", args)
    assert args["generated_code"] == ""


# ---------------------------------------------------------------------------
# summarize_history (Session method)
# ---------------------------------------------------------------------------


def test_summarize_history_skips_when_under_threshold(monkeypatch):
    session = Session()
    for i in range(4):
        session.history.add_user_message(f"msg {i}")
        session.history.add_ai_message(f"reply {i}")

    session.summarize_history(object())
    assert session.state.conversation_summary is None
    assert session.state.summary_cursor == 0


def test_summarize_history_calls_llm_when_over_threshold(monkeypatch):
    session = Session()
    for i in range(SUMMARIZE_THRESHOLD + 2):
        session.history.add_user_message(f"msg {i}")
        session.history.add_ai_message(f"reply {i}")

    def fake_invoke(llm, messages, **kwargs):
        return _MockResponse("User explored tech stocks and ran an RSI backtest.")

    monkeypatch.setattr("alpha_agents.agent.session.invoke_with_rate_limit", fake_invoke)

    session.summarize_history(object())
    assert session.state.conversation_summary == (
        "User explored tech stocks and ran an RSI backtest."
    )
    expected_cursor = len(session.history.messages) - RECENT_MESSAGES_KEEP
    assert session.state.summary_cursor == expected_cursor


def test_summarize_history_does_not_resummarize_same_messages(monkeypatch):
    session = Session()
    for i in range(SUMMARIZE_THRESHOLD + 2):
        session.history.add_user_message(f"msg {i}")
        session.history.add_ai_message(f"reply {i}")

    call_count = 0

    def fake_invoke(llm, messages, **kwargs):
        nonlocal call_count
        call_count += 1
        return _MockResponse("Summary.")

    monkeypatch.setattr("alpha_agents.agent.session.invoke_with_rate_limit", fake_invoke)

    session.summarize_history(object())
    session.summarize_history(object())
    assert call_count == 1


def test_summarize_history_gracefully_handles_llm_failure(monkeypatch):
    session = Session()
    for i in range(SUMMARIZE_THRESHOLD + 2):
        session.history.add_user_message(f"msg {i}")
        session.history.add_ai_message(f"reply {i}")

    def fake_invoke(llm, messages, **kwargs):
        raise RuntimeError("LLM down")

    monkeypatch.setattr("alpha_agents.agent.session.invoke_with_rate_limit", fake_invoke)

    session.summarize_history(object())
    assert session.state.conversation_summary is None
    assert session.state.summary_cursor == 0


def test_build_messages_with_summary():
    agent = ValidationTeamAgent.__new__(ValidationTeamAgent)
    session = Session()
    session.state.conversation_summary = "User explored tech stocks earlier."
    session.state.summary_cursor = 4
    for i in range(6):
        session.history.add_user_message(f"msg {i}")
        session.history.add_ai_message(f"reply {i}")

    messages = agent._build_messages(ArtifactType.GENERAL, session, "next question")

    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert "[Conversation summary]" in messages[1]["content"]
    assert "tech stocks" in messages[1]["content"]
    assert messages[2]["role"] == "assistant"
    assert messages[2]["content"] == "Understood, I have the conversation context."
    assert messages[3] == {"role": "user", "content": "msg 2"}
    assert messages[-1] == {"role": "user", "content": "next question"}
