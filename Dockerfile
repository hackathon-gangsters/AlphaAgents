# ---------- build stage ----------
FROM python:3.12-slim AS builder

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
RUN uv sync --no-install-project --frozen --no-dev

# ---------- runtime stage ----------
FROM python:3.12-slim

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

COPY alpha_agents/ ./alpha_agents/
COPY data/ ./data/
COPY metadata/ ./metadata/

EXPOSE 8000

# Shell-form CMD so ${PORT} is honored on Cloud Run (injects PORT=8080) while
# defaulting to 8000 for local/Compose use.
CMD uvicorn alpha_agents.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2
