"""Workflow entrypoint.

``run_workflow`` is the seam the sandbox process invokes per job.  It drives the
Google Antigravity analyst team (``team.run_team``) and returns the synthesized
answer string.  It runs inside the per-job ``k2-workflow`` container, so the
injected ``secrets`` (incl. ``GEMINI_API_KEY``) are already in the environment
for the SDK to read.
"""

from __future__ import annotations

import asyncio

from agent_runtime.models import JobSpec
from agent_runtime.workflow.team import run_team


def run_workflow(
    spec: JobSpec,
    skills: list[str],
    secrets: dict[str, str],
) -> str:
    """Execute the analyst team for a job and return its answer.

    Args:
        spec: the submitted job request (``message`` is the task, ``history`` the
            prior turns).
        skills: resolved skill names available for this run.
        secrets: forwarded secrets (already in ``os.environ`` for the SDK).

    Returns:
        The team's final answer as a plain string.
    """
    return asyncio.run(run_team(spec.message, spec.history, skills))
