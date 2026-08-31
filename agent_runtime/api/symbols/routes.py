"""Symbol search route.

    GET /symbols?q=NV&limit=10  -- ranked ticker matches for autocomplete

Backed by the in-memory catalog in ``agent_runtime.symbols`` (loaded from the
shared universe CSV).  Returns ``[]`` for an empty/short query.
"""

from __future__ import annotations

from fastapi import APIRouter

from agent_runtime.symbols import search_symbols

router = APIRouter(tags=["symbols"])


@router.get("/symbols")
async def list_symbols(q: str = "", limit: int = 10) -> list[dict[str, str]]:
    """Return up to ``limit`` catalog rows matching ``q`` (symbol or name)."""
    return search_symbols(q, limit)
