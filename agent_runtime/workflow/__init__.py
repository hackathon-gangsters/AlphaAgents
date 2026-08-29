"""Agent workflow harness.

``run_workflow`` is imported lazily so the runtime's transport contracts can
refer to validation result models without importing the worker entrypoint while
``agent_runtime.models`` is still being initialized.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.models import JobResultEnvelope, JobSpec


def run_workflow(
    spec: JobSpec,
    skills: list[str],
    secrets: dict[str, str],
) -> JobResultEnvelope:
    """Execute one typed workflow result through the runtime seam."""
    from agent_runtime.workflow.base import run_workflow as _run_workflow

    return _run_workflow(spec, skills, secrets)


__all__ = ["run_workflow"]
