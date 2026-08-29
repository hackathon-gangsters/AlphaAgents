"""Web tools for the OpenAI backend"""

from __future__ import annotations

import json

import httpx
from bs4 import BeautifulSoup
from langchain_core.tools import tool

from agent_runtime.workflow.backends.base import Capability

_MAX_URL_CHARS = 8000


@tool
def search_web(query: str, max_results: int = 5) -> str:
    """Search the web and return the top results as JSON.

    Each result has ``title``, ``href``, and ``body`` (snippet). Use this to
    find recent, credible sources before reading a specific page.
    """
    try:
        from ddgs import DDGS

        with DDGS() as ddgs:
            hits = list(ddgs.text(query, max_results=max_results))
        return json.dumps(hits, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001 - tools must fail soft
        return f"search_web error: {exc}"


@tool
def read_url_content(url: str) -> str:
    """Fetch a URL and return its readable text content (truncated).

    Use after ``search_web`` to read a specific page you found.
    """
    try:
        resp = httpx.get(url, timeout=15, follow_redirects=True)
        resp.raise_for_status()
        text = BeautifulSoup(resp.text, "html.parser").get_text(" ", strip=True)
        return text[:_MAX_URL_CHARS]
    except Exception as exc:  # noqa: BLE001 - tools must fail soft
        return f"read_url_content error: {exc}"


# Neutral capability -> concrete langchain tool.
_CAPABILITY_TOOLS = {
    Capability.SEARCH_WEB: search_web,
    Capability.READ_URL: read_url_content,
}


def tools_for(capabilities: frozenset[Capability]) -> list:
    """Resolve neutral capabilities to concrete langchain web tools."""
    return [_CAPABILITY_TOOLS[c] for c in Capability if c in capabilities]
