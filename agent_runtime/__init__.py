"""Alpha Agents agent runtime service.

A standalone service (sibling of the ``alpha_agents`` backend) that accepts agent
jobs over a thin HTTP API and executes them as durable Inngest functions, with
skills + secrets injected (and, in Stage D, a per-job Docker sandbox).

Packages:
    models          -- job contract shared by API, store, and functions
    store/          -- JobStore abstraction (in-memory + Redis)
    config          -- env-driven settings + backend selector enum
    backend         -- Backend wrapper (job store) selected from config
    inngest_client     -- shared Inngest client (send + serve)
    inngest_function/  -- agent_workflow: the Inngest function that runs the workflow
    api/            -- FastAPI service (POST /jobs, GET /jobs/{id}, /api/inngest, /health)
    skills          -- resolves bind-mounted skill names
    workflow/       -- run_workflow entrypoint (placeholder)
"""
