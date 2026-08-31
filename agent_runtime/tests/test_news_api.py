"""Tests for the news catalog + API (GET /news).

``yf.Ticker`` is stubbed inside ``agent_runtime.news`` so no Yahoo call is made.
Articles use yfinance's nested ``content`` shape so the real ``_extract_article_data``
parser runs.  One symbol is made to raise to prove graceful per-symbol degradation.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

import agent_runtime.news as news
from agent_runtime.api.app import app

client = TestClient(app)


def _article(title: str, pub: str) -> dict:
    return {
        "content": {
            "title": title,
            "summary": f"{title} summary",
            "provider": {"displayName": "Reuters"},
            "canonicalUrl": {"url": f"https://news/{title}"},
            "pubDate": pub,
        }
    }


class _FakeTicker:
    _DATA = {
        "AAPL": [
            _article("Apple older", "2024-01-01T00:00:00Z"),
            _article("Apple newer", "2024-03-01T00:00:00Z"),
        ],
        "MSFT": [_article("Microsoft mid", "2024-02-01T00:00:00Z")],
    }

    def __init__(self, symbol: str) -> None:
        self._symbol = symbol

    def get_news(self, count: int = 8) -> list[dict]:
        if self._symbol == "BOOM":
            raise RuntimeError("provider down")
        return self._DATA.get(self._symbol, [])


def _stub(monkeypatch) -> None:
    monkeypatch.setattr(news.yf, "Ticker", _FakeTicker)


def test_merges_and_sorts_newest_first(monkeypatch):
    _stub(monkeypatch)
    resp = client.get("/news", params={"symbols": "AAPL,MSFT"})
    assert resp.status_code == 200
    titles = [item["title"] for item in resp.json()]
    assert titles == ["Apple newer", "Microsoft mid", "Apple older"]
    first = resp.json()[0]
    assert first["symbol"] == "AAPL"
    assert first["publisher"] == "Reuters"
    assert first["link"] == "https://news/Apple newer"


def test_failing_symbol_is_skipped(monkeypatch):
    _stub(monkeypatch)
    resp = client.get("/news", params={"symbols": "BOOM,MSFT"})
    assert [item["symbol"] for item in resp.json()] == ["MSFT"]


def test_empty_symbols_returns_empty(monkeypatch):
    _stub(monkeypatch)
    assert client.get("/news", params={"symbols": ""}).json() == []


def test_dedupes_symbols(monkeypatch):
    _stub(monkeypatch)
    resp = client.get("/news", params={"symbols": "AAPL,aapl"})
    assert [item["title"] for item in resp.json()] == ["Apple newer", "Apple older"]
