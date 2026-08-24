# Agent Skills

This folder is the **host source of truth** for agent skills used by the Alpha Agents
agent runtime service (`agent_runtime/`).

It is **bind-mounted read-only** into every runtime container at `/app/skills`
(see `docker-compose.yml` / `docker-compose.prod.yml`). It is intentionally **not**
baked into the image — edit a skill file on the host and workers pick it up on the
next job, no rebuild required.

## Format

Each skill is a single Markdown file named `<skill_name>.md`:

```
skills/
  README.md
  <skill_name>.md
```

A job requests skills by name via the `skills` field of a `JobSpec`
(e.g. `{"session_id": "...", "message": "...", "skills": ["momentum"]}`).
The worker loads `skills/<name>.md` for each requested name and passes the
parsed `Skill` objects into `run_workflow(...)`.

## Notes

- The loader (`agent_runtime/skills.py`) reads files from `RUNTIME_SKILLS_DIR`
  (default `/app/skills` inside containers).
- All workers currently share this one folder — every agent can see every skill
  file. Per-agent scoping (e.g. `skills/analyst/`, `skills/research/`) is deferred
  to the workflow-design plan.
- Skill *content* design (what instructions each skill contains) is out of scope
  for the current runtime-service iteration.
