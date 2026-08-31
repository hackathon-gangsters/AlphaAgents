"""Inngest functions for the agent runtime."""

from agent_runtime.inngest_function.agent_workflow import run_agent_workflow
from agent_runtime.inngest_function.ticker_scan import scan_watchlist

# Every function in this list is served at /api/inngest (see api/app.py).
functions = [run_agent_workflow, scan_watchlist]

__all__ = ["functions", "run_agent_workflow", "scan_watchlist"]
