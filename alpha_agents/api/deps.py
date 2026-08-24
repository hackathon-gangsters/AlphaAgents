"""Shared dependencies for API routes.

All routes import the agent from here to ensure a single K2QuantAgent
instance with a shared session store.
"""

from alpha_agents.agent.orchestrator import K2QuantAgent

agent = K2QuantAgent()
