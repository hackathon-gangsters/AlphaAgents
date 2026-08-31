from __future__ import annotations

import pytest

from agent_runtime.workflow.analyst import team as analyst_team
from agent_runtime.workflow.analyst.schema import AnalystReport


@pytest.mark.parametrize(
    ("analyst", "message"),
    [
        ("news", "No relevant news information was found for this request."),
        ("sentiment", "No relevant sentiment information was found for this request."),
        ("fundamental", "No relevant fundamental information was found for this request."),
        ("market", "No relevant market information was found for this request."),
        ("macro", "No relevant macroeconomic information was found for this request."),
    ],
)
def test_successful_empty_analyst_report_is_normalized(analyst: str, message: str):
    report = AnalystReport(analyst=analyst, limitations=["Upstream returned no data."])

    normalized = analyst_team._normalize_empty_report(report)

    assert normalized.findings == []
    assert normalized.limitations == [message]


async def test_successful_empty_run_completes_instead_of_failing(monkeypatch):
    async def fake_run_agent(*args, **kwargs):
        return AnalystReport(analyst="macro", limitations=["No FRED data applies."])

    stages: list[str] = []

    async def fake_stage(stage, *, status, actor="analyst_orchestrator"):
        stages.append(status)

    monkeypatch.setattr(analyst_team, "run_agent_with_response_model", fake_run_agent)
    monkeypatch.setattr(analyst_team, "_emit_analyst_stage", fake_stage)
    spec = next(item for item in analyst_team.ANALYST_SUBAGENTS if item.name == "macro_analyst")

    result = await analyst_team.run_one_analyst(spec, "Analyze NVDA")

    assert result["findings"] == []
    assert result["limitations"] == [
        "No relevant macroeconomic information was found for this request."
    ]
    assert stages == ["started", "completed"]


async def test_recovered_analyst_exception_completes_with_neutral_limitation(monkeypatch):
    async def fake_run_agent(*args, **kwargs):
        raise RuntimeError("provider unavailable")

    events: list[tuple[str, str, str | None]] = []

    async def fake_emit(event):
        events.append((event.kind, event.actor, event.text))

    async def fake_stage(stage, *, status, actor="analyst_orchestrator"):
        events.append(("workflow_stage", actor, status))

    monkeypatch.setattr(analyst_team, "run_agent_with_response_model", fake_run_agent)
    monkeypatch.setattr(analyst_team.trace_client, "emit", fake_emit)
    monkeypatch.setattr(analyst_team, "_emit_analyst_stage", fake_stage)
    spec = next(item for item in analyst_team.ANALYST_SUBAGENTS if item.name == "macro_analyst")

    result = await analyst_team.run_one_analyst(spec, "Analyze NVDA")

    assert result == {
        "analyst": "macro",
        "findings": [],
        "limitations": ["No usable macro findings were produced for this request."],
    }
    assert events == [
        ("workflow_stage", "macro_analyst", "started"),
        ("diagnostic", "macro_analyst", "Recovered analyst exception: RuntimeError: provider unavailable"),
        ("workflow_stage", "macro_analyst", "completed"),
    ]
