"""Tests for the Evidence Store: Redis hash helpers, collector + retrieval API,
and the analyst emit path (mocked — no network/Gemini)."""

from __future__ import annotations

import fakeredis
from fastapi.testclient import TestClient

from agent_runtime.api import deps
from agent_runtime.api.app import app
from agent_runtime.constants import EVIDENCE_TTL_SECONDS, evidence_key
from agent_runtime.evidence import EvidenceStore
from agent_runtime.workflow.analyst.schema import EvidenceRecord


# --- store helpers ---
async def test_save_and_get_roundtrip():
    r = fakeredis.FakeAsyncRedis()
    store = EvidenceStore(r)
    rec = EvidenceRecord(evidence_id="sentiment_01", data={"claim": "bullish"})
    await store.save("j1", rec)

    got = await store.get("j1", "sentiment_01")
    assert got == rec
    # scoped per job: same id under a different job is absent
    assert await store.get("other", "sentiment_01") is None


async def test_get_missing_returns_none():
    store = EvidenceStore(fakeredis.FakeAsyncRedis())
    assert await store.get("j1", "nope") is None


async def test_save_all_and_get_all_sorted():
    store = EvidenceStore(fakeredis.FakeAsyncRedis())
    records = [
        EvidenceRecord(evidence_id="news_02", data={"claim": "b"}),
        EvidenceRecord(evidence_id="market_01", data={"claim": "a"}),
    ]
    await store.save_all("j1", records)

    got = await store.get_all("j1")
    assert [e.evidence_id for e in got] == ["market_01", "news_02"]  # id-sorted


async def test_save_all_empty_is_noop():
    r = fakeredis.FakeAsyncRedis()
    await EvidenceStore(r).save_all("j1", [])
    assert await EvidenceStore(r).get_all("j1") == []
    assert await r.exists(evidence_key("j1")) == 0


async def test_save_sets_ttl():
    r = fakeredis.FakeAsyncRedis()
    await EvidenceStore(r).save("j1", EvidenceRecord(evidence_id="e1"))
    ttl = await r.ttl(evidence_key("j1"))
    assert 0 < ttl <= EVIDENCE_TTL_SECONDS


# --- collector + retrieval API ---
client = TestClient(app)


def test_collect_and_retrieve_evidence(monkeypatch):
    fake = fakeredis.FakeAsyncRedis()
    monkeypatch.setattr(deps, "trace_redis", fake)

    post = client.post(
        "/internal/evidence/jobX",
        json={"evidence_id": "macro_01", "data": {"claim": "rates hold"}},
    )
    assert post.status_code == 204

    all_resp = client.get("/jobs/jobX/evidence")
    assert all_resp.status_code == 200
    assert all_resp.json() == [
        {"evidence_id": "macro_01", "data": {"claim": "rates hold"}}
    ]

    one = client.get("/jobs/jobX/evidence/macro_01")
    assert one.status_code == 200
    assert one.json()["evidence_id"] == "macro_01"


def test_get_unknown_evidence_returns_404(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    resp = client.get("/jobs/jobX/evidence/missing")
    assert resp.status_code == 404


# --- analyst emit path ---
async def test_run_one_analyst_emits_evidence_before_completion(monkeypatch):
    import agent_runtime.workflow.analyst.team as analyst_team
    from agent_runtime.workflow.analyst.schema import AnalystReport

    async def fake_run_agent(*args, **kwargs):
        return AnalystReport.model_validate(
            {
                "analyst": "market",
                "findings": [
                    {
                        "evidence_id": "market_01",
                        "claim": "market claim",
                        "data": {"value": 1},
                    }
                ],
                "limitations": [],
            }
        )

    events: list[str] = []

    async def fake_emit(record):
        events.append(f"evidence:{record.evidence_id}")

    async def fake_stage(stage, *, status, actor="analyst_orchestrator"):
        events.append(f"stage:{status}")

    monkeypatch.setattr(analyst_team, "run_agent_with_response_model", fake_run_agent)
    monkeypatch.setattr(analyst_team.evidence_client, "emit", fake_emit)
    monkeypatch.setattr(analyst_team, "_emit_analyst_stage", fake_stage)

    spec = next(
        item for item in analyst_team.ANALYST_SUBAGENTS if item.name == "market_analyst"
    )
    result = await analyst_team.run_one_analyst(spec, "analyze NVDA")

    assert result["findings"][0]["evidence_id"] == "market_01"
    assert events == ["stage:started", "evidence:market_01", "stage:completed"]
