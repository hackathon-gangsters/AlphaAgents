"""Tests for the symbol search catalog + API (GET /symbols).

Uses a hermetic temp CSV pointed at by ``agent_runtime.symbols.SYMBOLS_CSV``
(the lru_cache is cleared around each test), so no repo/container file is needed.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import agent_runtime.symbols as symbols
from agent_runtime.api.app import app

client = TestClient(app)

_CSV = """symbol,name,sector,industry
AAPL,Apple,Information Technology,Tech Hardware
NVDA,NVIDIA,Information Technology,Semiconductors
NRG,NRG Energy,Utilities,Electric Utilities
MSFT,Microsoft,Information Technology,Software
ABBV,AbbVie,Health Care,Biotechnology
"""


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    csv_path = tmp_path / "symbols.csv"
    csv_path.write_text(_CSV, encoding="utf-8")
    monkeypatch.setattr(symbols, "SYMBOLS_CSV", str(csv_path))
    symbols._catalog.cache_clear()
    yield
    symbols._catalog.cache_clear()


def test_symbol_prefix_ranked_first(catalog):
    resp = client.get("/symbols", params={"q": "N"})
    assert resp.status_code == 200
    hits = [r["symbol"] for r in resp.json()]
    # Symbol-prefix matches (NVDA, NRG) rank above name-substring-only matches.
    assert hits[:2] == ["NRG", "NVDA"]  # symbol-prefix, then symbol-sorted


def test_matches_by_name(catalog):
    hits = [r["symbol"] for r in client.get("/symbols", params={"q": "micro"}).json()]
    assert hits == ["MSFT"]  # matched via name "Microsoft"


def test_respects_limit(catalog):
    resp = client.get("/symbols", params={"q": "a", "limit": 1})
    assert len(resp.json()) == 1


def test_empty_query_returns_empty(catalog):
    assert client.get("/symbols", params={"q": ""}).json() == []


def test_missing_catalog_degrades_to_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(symbols, "SYMBOLS_CSV", str(tmp_path / "nope.csv"))
    symbols._catalog.cache_clear()
    try:
        assert client.get("/symbols", params={"q": "AAPL"}).json() == []
    finally:
        symbols._catalog.cache_clear()
