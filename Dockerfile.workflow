# Per-job agent workflow image. One container is launched per job by the
# runtime's Inngest step (see agent_runtime/sandbox_runner.py). It reads the
# job from K2_JOB_INPUT, runs the workflow, and prints the result to stdout.
#
# ---------- build stage ----------
FROM python:3.12-slim AS builder

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
RUN uv sync --no-install-project --frozen --no-dev
# Keep the workflow image honest about the provider that validation jobs use.
# The exact version is pinned in pyproject.toml and resolved by uv.lock.
RUN /app/.venv/bin/python -c "import yfinance; assert yfinance.__version__ == '1.1.0'"

# ---------- runtime stage ----------
FROM python:3.12-slim

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
# Read-only rootfs friendly: don't write .pyc files.
ENV PYTHONDONTWRITEBYTECODE=1

COPY agent_runtime/ ./agent_runtime/
# Skills are wired into the agent via LocalAgentConfig(skills_paths=[/app/skills]).
COPY skills/ ./skills/

# Run as non-root (matches the sandbox's user override).
RUN useradd -u 1000 -m appuser
USER 1000

CMD ["python", "-m", "agent_runtime.workflow_runner"]
