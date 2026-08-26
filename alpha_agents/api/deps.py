"""Shared dependencies for API routes.

All routes import the agent from here to ensure a single ValidationTeamAgent
instance with a shared session store.
"""

from alpha_agents.agent.orchestrator import ValidationTeamAgent

agent = ValidationTeamAgent()
