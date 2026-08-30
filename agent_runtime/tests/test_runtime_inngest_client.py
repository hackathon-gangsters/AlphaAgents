"""Tests for the Inngest client factory."""

from __future__ import annotations

import inngest

from agent_runtime.constants import INNGEST_APP_ID
from agent_runtime.inngest_client import build_inngest_client, inngest_client


def test_module_client_has_app_id():
    assert inngest_client.app_id == INNGEST_APP_ID


def test_build_returns_inngest_client():
    client = build_inngest_client()
    assert isinstance(client, inngest.Inngest)
    assert client.app_id == "alphaagent-runtime"
