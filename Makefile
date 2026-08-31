.PHONY: frontend dev \
	runtime-build runtime-up runtime runtime-down runtime-restart runtime-logs runtime-ps \
	stack stack-up stack-down stack-logs stack-ps

frontend:
	cd frontend && npm install
	cd frontend && npm run dev

dev: runtime-up
	@$(MAKE) frontend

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
# Full Alpha Agents stack: frontend + redis + inngest + docker-socket-proxy
# + runtime-api, and the alphaagent-workflow
# sandbox image. Requires Docker and a .env (see .env.example).
# ----------------------------------------------------------------------
stack-up: runtime-build
	docker compose up -d --build
	@echo ""
	@echo "Alpha Agents is up:"
	@echo "  Frontend / admin:   http://localhost:3000        ( / , /admin , /admin/chat )"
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
