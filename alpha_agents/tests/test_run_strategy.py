"""Tests for the POST /api/run-strategy endpoint."""

import datetime

from fastapi.testclient import TestClient

from alpha_agents.api.app import app
from alpha_agents.api.deps import agent
from alpha_agents.backtest.models import (
    BacktestMetrics,
    BacktestResult,
    StrategyConfig,
    TimeSeriesPoint,
)

client = TestClient(app)

_VALID_REQUEST = {
    "session_id": "test-session",
    "entry_rule": "SMA(20) > SMA(50)",
    "exit_rule": "SMA(20) < SMA(50)",
    "generated_code": "def generate_signals(data): pass",
    "start_date": "2015-01-01",
    "end_date": "2015-12-31",
    "symbols": ["AAPL", "MSFT"],
    "max_positions": 2,
}

_STUB_RESULT = BacktestResult(
    config=StrategyConfig(
        universe=["AAPL", "MSFT"],
        start_date=datetime.date(2015, 1, 1),
        end_date=datetime.date(2015, 12, 31),
        entry_rule="SMA(20) > SMA(50)",
        exit_rule="SMA(20) < SMA(50)",
        max_positions=2,
        generated_code="def generate_signals(data): pass",
    ),
    equity_curve=[TimeSeriesPoint(date=datetime.date(2015, 1, 2), value=100_000)],
    drawdown_series=[TimeSeriesPoint(date=datetime.date(2015, 1, 2), value=0.0)],
    trades=[],
    metrics=BacktestMetrics(
        total_return_pct=0.0,
        cagr_pct=0.0,
        max_drawdown_pct=0.0,
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        calmar_ratio=0.0,
        win_rate_pct=0.0,
        profit_factor=0.0,
        num_trades=0,
        avg_holding_days=0.0,
    ),
)


def test_run_strategy_returns_backtest_artifact(monkeypatch):
    monkeypatch.setattr(
        "alpha_agents.api.routes.run_strategy.BacktestEngine.run",
        lambda self, config: _STUB_RESULT,
    )

    resp = client.post("/api/run-strategy", json=_VALID_REQUEST)
    assert resp.status_code == 200

    body = resp.json()
    assert body["session_id"] == "test-session"
    assert body["data"]["type"] == "backtest"

    payload = body["data"]["payload"]
    assert "metrics" in payload
    assert "equityCurve" in payload
    assert "trades" in payload
    assert "strategyConfig" in payload
    assert "explanation" in payload


def test_run_strategy_validates_request():
    resp = client.post("/api/run-strategy", json={"session_id": "s1"})
    assert resp.status_code == 422


def test_run_strategy_records_artifact_in_session(monkeypatch):
    monkeypatch.setattr(
        "alpha_agents.api.routes.run_strategy.BacktestEngine.run",
        lambda self, config: _STUB_RESULT,
    )

    sid = "test-session-record"
    req = {**_VALID_REQUEST, "session_id": sid}
    resp = client.post("/api/run-strategy", json=req)
    assert resp.status_code == 200

    session = agent._get_session(sid)
    assert session.state.last_backtest_summary is not None
    assert "Total Return" in session.state.last_backtest_summary


def test_run_strategy_populates_analysis_store(monkeypatch):
    monkeypatch.setattr(
        "alpha_agents.api.routes.run_strategy.BacktestEngine.run",
        lambda self, config: _STUB_RESULT,
    )

    sid = "test-session-pipeline"
    req = {**_VALID_REQUEST, "session_id": sid}
    resp = client.post("/api/run-strategy", json=req)
    assert resp.status_code == 200

    session = agent._get_session(sid)
    store = session.state.analysis_store
    assert store is not None
    assert len(store.list_artifacts()) > 0


def test_run_strategy_shared_agent_same_session(monkeypatch):
    monkeypatch.setattr(
        "alpha_agents.api.routes.run_strategy.BacktestEngine.run",
        lambda self, config: _STUB_RESULT,
    )

    sid = "test-session-shared"
    req = {**_VALID_REQUEST, "session_id": sid}

    client.post("/api/run-strategy", json=req)
    client.post("/api/run-strategy", json=req)

    session = agent._get_session(sid)
    backtest_entries = [e for e in session.state.artifact_index if e.type == "backtest"]
    assert len(backtest_entries) == 2


def test_run_strategy_adds_history_messages(monkeypatch):
    monkeypatch.setattr(
        "alpha_agents.api.routes.run_strategy.BacktestEngine.run",
        lambda self, config: _STUB_RESULT,
    )

    sid = "test-session-history"
    req = {**_VALID_REQUEST, "session_id": sid}
    resp = client.post("/api/run-strategy", json=req)
    assert resp.status_code == 200

    from langchain_core.messages import AIMessage, HumanMessage

    session = agent._get_session(sid)
    messages = session.history.messages
    assert len(messages) == 2

    assert isinstance(messages[0], HumanMessage)
    assert "[System]" in messages[0].content
    assert "SMA(20) > SMA(50)" in messages[0].content

    assert isinstance(messages[1], AIMessage)
    assert "Backtest completed" in messages[1].content
    assert "Sharpe" in messages[1].content
