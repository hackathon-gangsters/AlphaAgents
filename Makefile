.PHONY: backend frontend dev \
	runtime-build runtime-up runtime runtime-down runtime-restart runtime-logs runtime-ps \
	stack stack-up stack-down stack-logs stack-ps \
	detector-start detector-stop detector-status detector-scan detector-events detector-reset \
	routing-start routing-stop routing-status

backend:
	uv sync --no-install-project --extra dev
	.venv/bin/uvicorn alpha_agents.api.app:app --reload --port 8000

frontend:
	cd frontend && npm install
	cd frontend && npm run dev

dev:
	@echo "Starting backend on :8000 and frontend on :5173..."
	@make backend & make frontend

# ----------------------------------------------------------------------
# Agent runtime service (agent_runtime/): redis + inngest + docker-socket-proxy
# + runtime-api, plus the per-job alphaagent-workflow sandbox image.
# Requires Docker and a .env (copy from .env.example; set GEMINI_API_KEY).
# ----------------------------------------------------------------------
RUNTIME_SERVICES = redis inngest docker-socket-proxy runtime-api

# Build the per-job workflow sandbox image (the agents run inside this).
runtime-build:
	docker build -f Dockerfile.workflow -t alphaagent-workflow:latest .

# Bring up the agent runtime stack (builds images first).
runtime-up: runtime-build
	docker compose up -d --build $(RUNTIME_SERVICES)
	@echo "Runtime API:        http://localhost:8100  (/health, POST /jobs)"
	@echo "Inngest dashboard:  http://localhost:8288"
	@echo "Admin panel:        run 'make frontend' -> http://localhost:5173/admin"

# Alias.
runtime: runtime-up

# Rebuild the workflow image + recreate runtime-api (after code changes).
runtime-restart: runtime-build
	docker compose up -d --build runtime-api

runtime-down:
	docker compose down

runtime-logs:
	docker compose logs -f runtime-api

runtime-ps:
	docker compose ps

# ----------------------------------------------------------------------
# Full alpha_agents stack (everything in docker-compose.yml): backend + frontend
# + redis + inngest + docker-socket-proxy + runtime-api, and the alphaagent-workflow
# sandbox image. Requires Docker and a .env (see .env.example).
# ----------------------------------------------------------------------
stack-up: runtime-build
	docker compose up -d --build
	@echo ""
	@echo "alpha_agents full stack is up:"
	@echo "  Frontend / admin:   http://localhost:3000        ( / , /admin , /admin/chat )"
	@echo "  alpha_agents backend:   http://localhost:8000"
	@echo "  Runtime API:        http://localhost:8100        ( /health, POST /jobs )"
	@echo "  Inngest dashboard:  http://localhost:8288"

# Alias.
stack: stack-up

stack-down:
	docker compose down

stack-logs:
	docker compose logs -f

stack-ps:
	docker compose ps

# ----------------------------------------------------------------------
# Event Detector control (docs/design/event-detector.md).
#
# The detector's scan functions are always registered with Inngest; these
# targets flip a Redis switch the functions read when they wake, so starting
# and stopping never needs a restart and both survive one.
# ----------------------------------------------------------------------
RUNTIME_API ?= http://localhost:8100
# Which scan `make detector-scan` runs: price_volume | earnings | filings | all
SCAN ?= all

# Start automatic scanning. The first scan per symbol seeds its cursor and
# emits nothing; detections begin on the scan after that.
detector-start:
	@curl -fsS -X POST $(RUNTIME_API)/detector/start | python3 -m json.tool

# Stop automatic scanning. Cursors are kept, so restarting resumes rather than
# replaying history.
detector-stop:
	@curl -fsS -X POST $(RUNTIME_API)/detector/stop | python3 -m json.tool

# Is it on, what is it watching, what has it seen.
detector-status:
	@curl -fsS $(RUNTIME_API)/detector/status | python3 -m json.tool

# Run one scan now without waiting for its cron. Forced, so it works while
# automatic scanning is stopped:  make detector-scan SCAN=price_volume
detector-scan:
	@curl -fsS -X POST "$(RUNTIME_API)/detector/scan?scan=$(SCAN)&force=true" | python3 -m json.tool

detector-events:
	@curl -fsS $(RUNTIME_API)/detector/events | python3 -m json.tool

# Forget every watermark, re-arming a cold start (useful when re-running a demo).
detector-reset:
	@curl -fsS -X DELETE $(RUNTIME_API)/detector/cursors | python3 -m json.tool

# --- Routing: the expensive switch ------------------------------------------
# Detection only records events. Routing turns each one into a full campaign
# (Analyst -> Research -> Validation), so it is switched separately and is
# capped by ROUTER_MAX_JOBS_PER_DAY and ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY.
routing-start:
	@curl -fsS -X POST $(RUNTIME_API)/detector/routing/start | python3 -m json.tool

routing-stop:
	@curl -fsS -X POST $(RUNTIME_API)/detector/routing/stop | python3 -m json.tool

# Recent routing decisions, skips included.
routing-status:
	@curl -fsS $(RUNTIME_API)/detector/routings | python3 -m json.tool
