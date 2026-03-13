# AgentOps Lab

An environment-backed engineering agent system that executes scoped software tasks
in Docker codebase sandboxes, persists run state in Postgres, captures structured
telemetry, and exposes everything through a web dashboard.

## Phase 1 — Foundational Loop

```
Dashboard → Coordinator (FastAPI) → Worker → Docker Sandbox → Postgres
                  ↕ heartbeat/result HTTP        ↕ events
              Reaper + Reconciler           append-only event log
```

### Service Topology

| Service | Port | Role |
|---|---|---|
| **Coordinator** | 8000 | FastAPI — owns all DB writes, lifecycle, APIs |
| **Worker** | — | Polls coordinator, claims attempts, runs sandbox |
| **Postgres** | 5432 | Run/attempt/event/artifact persistence |
| **Frontend** | 5173 | React dashboard — polls coordinator API only |

## Quick Start

### Prerequisites

- Docker Desktop (with Docker Engine running)
- GNU Make (or run commands manually)

### 1. Create your `.env`

```bash
cp .env.example .env
```

### 2. Bootstrap (build sandbox image + services + migrate)

```bash
make bootstrap
```

### 3. Open

- **Dashboard**: http://localhost:5173
- **API docs**: http://localhost:8000/docs
- **Health**: http://localhost:8000/health

## How a Run Works

1. User submits a run via the dashboard (code to execute)
2. Coordinator creates a `Run` (PENDING → QUEUED) and first `Attempt` (PENDING → QUEUED)
3. Worker polls `/v1/attempts/claim`, claims the attempt (→ STARTING)
4. Worker launches hardened Docker sandbox container
5. Worker reports `sandbox-started` (attempt → RUNNING, run → RUNNING)
6. Worker sends heartbeats every 15s
7. Sandbox completes → worker POSTs result to coordinator
8. Coordinator transitions run to terminal state (SUCCEEDED/FAILED/TIMED_OUT)
9. stdout/stderr stored as artifacts, all state changes as append-only events
10. Dashboard auto-refreshes and shows the full event timeline

## Run/Attempt State Machines

**Run**: PENDING → QUEUED → CONTEXT_LOADING → RUNNING → SUCCEEDED/FAILED/TIMED_OUT/CANCELLED

**Attempt**: PENDING → QUEUED → STARTING → RUNNING → SUCCEEDED/FAILED/TIMED_OUT/CANCELLED

## Sandbox Security

- Non-root user (uid 1000)
- `--network none`
- Read-only root filesystem
- tmpfs `/tmp` (64 MB)
- 256 MB memory limit
- 0.5 CPU quota
- 64 pids limit
- `--no-new-privileges`
- Args list only — no shell strings

## Commands

| Command | Description |
|---|---|
| `make up` | Start all services |
| `make down` | Stop and remove volumes |
| `make logs` | Tail coordinator logs |
| `make logs-worker` | Tail worker logs |
| `make logs-all` | Tail all service logs |
| `make migrate` | Run pending DB migrations |
| `make sandbox-image` | Rebuild sandbox Docker image |
| `make bootstrap` | Full first-run setup |

## Project Structure

```
.
├── backend/              Coordinator (FastAPI)
│   └── app/
│       ├── api/          HTTP routes (runs, attempts, events, artifacts, worker_api)
│       ├── coordinator/  State machines + lifecycle service
│       ├── db/           SQLAlchemy models + async session
│       ├── observer/     Phase 2 LLM hook (stub)
│       ├── schemas/      Pydantic I/O models
│       ├── reaper.py     Stale-attempt detection loop
│       └── reconciler.py Startup orphan-container cleanup
├── worker/               Execution worker (separate service)
│   └── worker/
│       ├── main.py       Poll loop
│       ├── executor.py   Claim → sandbox → result pipeline
│       ├── sandbox.py    Docker container launcher
│       ├── heartbeat.py  Periodic heartbeat to coordinator
│       └── coordinator_client.py  HTTP client for coordinator API
├── frontend/             React + Vite + Tailwind dashboard
│   └── src/
│       ├── api/          Typed API client
│       ├── pages/        Dashboard, RunDetail
│       └── components/   RunCard, AttemptTimeline, EventTimeline, ArtifactsPanel, ObserverPanel
├── sandbox/              Hardened Python execution image
└── infra/aws/            Phase 2 deployment notes
```

## Phase 2 Extension Points

Marked in code with `# PHASE2:` comments:

| Component | Extension |
|---|---|
| Worker transport | Swap polling for ARQ/Celery + Redis queue |
| Sandbox | Swap docker.sock for ECS RunTask |
| Observer | Wire to Bedrock/OpenAI streaming LLM |
| Events API | Add SSE endpoint for live push |
| Coordinator | Agent registry for multi-agent dispatch |
| Infra | Terraform for VPC, RDS, ECS, ALB, ECR |
