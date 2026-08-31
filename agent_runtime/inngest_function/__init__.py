"""Inngest functions for the agent runtime."""

from agent_runtime.detector.functions import functions as detector_functions
from agent_runtime.inngest_function.agent_workflow import (
    functions as workflow_functions,
)
from agent_runtime.inngest_function.agent_workflow import run_agent_workflow

# Everything served at /api/inngest.  The detector's scan functions are
# registered unconditionally and check the runtime on/off switch when they wake,
# so starting and stopping detection never needs a restart or an Inngest re-sync.
functions = [*workflow_functions, *detector_functions]

__all__ = ["detector_functions", "functions", "run_agent_workflow"]
