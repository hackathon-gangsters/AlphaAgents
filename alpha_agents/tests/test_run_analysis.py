"""Tests for the POST /api/run-analysis endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.api.app import app
from alpha_agents.api.deps import agent

client = TestClient(app)


def _seed_session_with_store(session_id: str) -> AnalysisStore:
    """Create a session with an AnalysisStore so the endpoint can run."""
    session = agent._get_session(session_id)
    store = AnalysisStore()
    store.put_metric("sharpe_ratio", 1.2)
    session.state.analysis_store = store
    return store


_VALID_REQUEST = {
    "session_id": "analysis-test",
    "message": "Analyze these backtest results",
}


class TestRunAnalysisEndpoint:
    def test_returns_422_when_missing_fields(self):
        resp = client.post("/api/run-analysis", json={"session_id": "s1"})
        assert resp.status_code == 422

    def test_returns_400_when_no_analysis_store(self):
        resp = client.post(
            "/api/run-analysis",
            json={"session_id": "no-store-session", "message": "analyze"},
        )
        assert resp.status_code == 400
        assert "No backtest results" in resp.json()["detail"]

    @patch(
        "alpha_agents.api.routes.run_analysis.AnalysisPipelineOrchestrator",
        autospec=True,
    )
    def test_success_returns_analysis_artifact(self, MockPipeline):
        _seed_session_with_store("analysis-test")

        instance = MockPipeline.return_value
        instance.run = AsyncMock(return_value="Strategy is robust.")
        instance.build_payload.return_value = {"blocks": [], "narrative": "ok"}

        resp = client.post("/api/run-analysis", json=_VALID_REQUEST)
        assert resp.status_code == 200

        body = resp.json()
        assert body["session_id"] == "analysis-test"
        assert body["data"]["type"] == "post_backtest_analysis"
        assert body["message"] == "Strategy is robust."

    @patch(
        "alpha_agents.api.routes.run_analysis.AnalysisPipelineOrchestrator",
        autospec=True,
    )
    def test_records_history_in_session(self, MockPipeline):
        sid = "analysis-history-test"
        _seed_session_with_store(sid)

        instance = MockPipeline.return_value
        instance.run = AsyncMock(return_value="Narrative text.")
        instance.build_payload.return_value = {"blocks": []}

        req = {**_VALID_REQUEST, "session_id": sid}
        resp = client.post("/api/run-analysis", json=req)
        assert resp.status_code == 200

        from langchain_core.messages import AIMessage, HumanMessage

        session = agent._get_session(sid)
        messages = session.history.messages
        assert len(messages) == 2
        assert isinstance(messages[0], HumanMessage)
        assert "[System]" in messages[0].content
        assert isinstance(messages[1], AIMessage)
        assert "Narrative text." in messages[1].content

    @patch(
        "alpha_agents.api.routes.run_analysis.AnalysisPipelineOrchestrator",
        autospec=True,
    )
    def test_pipeline_receives_correct_args(self, MockPipeline):
        sid = "analysis-args-test"
        store = _seed_session_with_store(sid)

        instance = MockPipeline.return_value
        instance.run = AsyncMock(return_value="Done.")
        instance.build_payload.return_value = {}

        req = {"session_id": sid, "message": "Is this overfit?"}
        client.post("/api/run-analysis", json=req)

        call_kwargs = MockPipeline.call_args
        assert call_kwargs.kwargs["store"] is store
        assert call_kwargs.kwargs["user_message"] == "Is this overfit?"

    @patch(
        "alpha_agents.api.routes.run_analysis.AnalysisPipelineOrchestrator",
        autospec=True,
    )
    def test_pipeline_error_returns_500(self, MockPipeline):
        _seed_session_with_store("analysis-error-test")

        instance = MockPipeline.return_value
        instance.run = AsyncMock(side_effect=RuntimeError("LLM failed"))

        req = {**_VALID_REQUEST, "session_id": "analysis-error-test"}
        resp = client.post("/api/run-analysis", json=req)
        assert resp.status_code == 500
        assert "LLM failed" in resp.json()["detail"]
