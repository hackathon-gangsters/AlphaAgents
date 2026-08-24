"""Timeline recorder for K2 agent orchestration steps."""

from __future__ import annotations

import json
from typing import Any


def build_llm_timeline_content(raw_model_content: str, fallback_content: str) -> str:
    return raw_model_content if raw_model_content.strip() else fallback_content


def build_request_timeline_content(
    raw_model_content: str, tool_args: dict[str, Any]
) -> str:
    return build_llm_timeline_content(
        raw_model_content,
        json.dumps(tool_args, ensure_ascii=True),
    )


class TimelineRecorder:
    """Records timeline entries as label/content pairs."""

    def __init__(self) -> None:
        self._entries: list[dict[str, str]] = []

    def record(self, label: str, content: str) -> None:
        self._entries.append({"label": label, "content": content})

    def build(self) -> list[dict[str, str]]:
        return list(self._entries)
