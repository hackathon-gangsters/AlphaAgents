"""Agent workflow harness.

The single seam the worker calls to execute a job.  Currently a placeholder;
the real ``analyst -> research`` topology will be implemented here on the
Google Antigravity SDK (see ``run_workflow``).
"""

from agent_runtime.workflow.base import run_workflow

__all__ = ["run_workflow"]
