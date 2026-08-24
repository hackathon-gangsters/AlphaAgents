"""Round-trips Gemini's thought_signature through langchain_openai tool calls.

Gemini 3 models sign their reasoning and attach the signature to each tool
call as `extra_content.google.thought_signature` (see
https://ai.google.dev/gemini-api/docs/generate-content/thought-signatures).
The signature must be echoed back on the next turn or the API rejects the
request with a 400. langchain_openai's dict<->message conversion doesn't know
about this Gemini-specific field and silently drops it (see
https://github.com/langchain-ai/langchain/issues/34056), so we patch the two
conversion functions to carry it through via `additional_kwargs`.

Importing this module applies the patch as a side effect.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai.chat_models import base as _base

_SIGNATURES_KEY = "gemini_thought_signatures"

_original_convert_dict_to_message = _base._convert_dict_to_message
_original_convert_message_to_dict = _base._convert_message_to_dict
_original_convert_delta_to_message_chunk = _base._convert_delta_to_message_chunk


def _convert_dict_to_message(_dict: dict[str, Any]) -> BaseMessage:
    message = _original_convert_dict_to_message(_dict)
    if isinstance(message, AIMessage):
        signatures = {
            tc["id"]: tc["extra_content"]
            for tc in _dict.get("tool_calls") or []
            if tc.get("extra_content")
        }
        if signatures:
            message.additional_kwargs[_SIGNATURES_KEY] = signatures
    return message


def _convert_message_to_dict(message: BaseMessage) -> dict[str, Any]:
    message_dict = _original_convert_message_to_dict(message)
    signatures = getattr(message, "additional_kwargs", {}).get(_SIGNATURES_KEY)
    if signatures and message_dict.get("tool_calls"):
        for tc in message_dict["tool_calls"]:
            if signature := signatures.get(tc.get("id")):
                tc["extra_content"] = signature
    return message_dict


def _convert_delta_to_message_chunk(_dict, default_class):
    chunk = _original_convert_delta_to_message_chunk(_dict, default_class)
    signatures = {
        tc["id"]: tc["extra_content"]
        for tc in _dict.get("tool_calls") or []
        if tc.get("id") and tc.get("extra_content")
    }
    if signatures and isinstance(chunk, AIMessage):
        chunk.additional_kwargs.setdefault(_SIGNATURES_KEY, {}).update(signatures)
    return chunk


_base._convert_dict_to_message = _convert_dict_to_message
_base._convert_message_to_dict = _convert_message_to_dict
_base._convert_delta_to_message_chunk = _convert_delta_to_message_chunk
