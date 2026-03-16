.PHONY: build up down migrate sandbox-image logs logs-worker shell-coordinator bootstrap test

# ── Build & run ───────────────────────────────────────────────────────────────
build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down -v

# ── Logs ──────────────────────────────────────────────────────────────────────
logs:
	docker compose logs -f coordinator

logs-worker:
	docker compose logs -f worker

logs-all:
	docker compose logs -f

# ── Database ──────────────────────────────────────────────────────────────────
migrate:
	docker compose exec coordinator alembic upgrade head

migrate-create:
	docker compose exec coordinator alembic revision --autogenerate -m "$(name)"

# ── Sandbox image ─────────────────────────────────────────────────────────────
sandbox-image:
	docker build -f sandbox/Dockerfile.sandbox -t agentsops-sandbox:latest ./sandbox

# ── Dev helpers ───────────────────────────────────────────────────────────────
shell-coordinator:
	docker compose exec coordinator bash

shell-worker:
	docker compose exec worker bash

# ── Tests ────────────────────────────────────────────────────────────────────
test:
	docker compose exec coordinator pytest tests/ -v --tb=short

# ── Full local bootstrap (first run) ─────────────────────────────────────────
bootstrap: sandbox-image build up
	@echo "Waiting for services..."
	@sleep 5
	$(MAKE) migrate
	@echo ""
	@echo "AgentOps Lab is running:"
	@echo "  Coordinator -> http://localhost:8000"
	@echo "  API docs    -> http://localhost:8000/docs"
	@echo "  Frontend    -> http://localhost:5173"
	@echo "  Worker      -> polling coordinator for attempts"
