"""Inngest client for the agent runtime.

A single module-level ``inngest.Inngest`` client, used both to *send* the
``agent/job.submitted`` event (from ``POST /jobs``) and to register/serve the
function that runs the workflow.  Built from config so it targets a self-hosted
Inngest server in dev (``INNGEST_DEV=1``) or production (keys + base URL).
"""

from __future__ import annotations

import inngest

from agent_runtime.config import (
    INNGEST_BASE_URL,
    INNGEST_DEV,
    INNGEST_EVENT_KEY,
    INNGEST_SIGNING_KEY,
)
from agent_runtime.constants import INNGEST_APP_ID


def build_inngest_client() -> inngest.Inngest:
    """Construct the Inngest client from configuration.

    ``INNGEST_BASE_URL`` (when set) points both the API and event endpoints at a
    self-hosted Inngest server. Event/signing keys are only needed in production
    (``INNGEST_DEV=0``).
    """
    kwargs: dict = {
        "app_id": INNGEST_APP_ID,
        "is_production": not INNGEST_DEV,
    }
    if INNGEST_BASE_URL:
        kwargs["api_base_url"] = INNGEST_BASE_URL
        kwargs["event_api_base_url"] = INNGEST_BASE_URL
    if INNGEST_EVENT_KEY:
        kwargs["event_key"] = INNGEST_EVENT_KEY
    if INNGEST_SIGNING_KEY:
        kwargs["signing_key"] = INNGEST_SIGNING_KEY
    return inngest.Inngest(**kwargs)


inngest_client = build_inngest_client()
