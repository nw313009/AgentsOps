# Phase 1 — Known Weaknesses and Phase 2 Backlog

This document records accepted Phase 1 limitations, the rationale for each,
and the specific work required to resolve them before production hardening.

---

## Accepted Phase 1 Status

Phase 1 is **accepted for local development** as of 2026-03-13.

Verified behaviors:
- Multiple heartbeats occur during sandbox execution at the correct ~15 s cadence
- Worker trace context re-joins the coordinator trace for the main execution path
  (`sandbox_launch_started` through `run_succeeded` share one `trace_id`)
- Runs complete cleanly with correct terminal state (`succeeded`, `exit_code=0`)

---

## Known Weaknesses — Must Fix Before Production

### W-1 · `attempts.trace_id` is overloaded with a full W3C traceparent

**Current state:** `attempts.trace_id VARCHAR(64)` stores the string
`00-{traceId}-{spanId}-01` so the worker can call `propagate.extract()`.
This means the column cannot be used as a plain 32-hex trace ID for SQL
joins or filtering.

**Impact:** Any query that treats `trace_id` as a bare hex string (e.g., JOIN
with `run_events.trace_id`) will silently fail or require a `SUBSTR` hack.

**Fix (Phase 2):**
1. Add a dedicated `traceparent VARCHAR(64)` column to `attempts`.
2. Keep `trace_id VARCHAR(64)` as a plain 32-hex string extracted from the span.
3. Write a migration: parse existing `trace_id` rows to split them into the
   two new columns.
4. Update `coordinator/service.py` (`_create_attempt`) to populate both fields.
5. Update `worker/telemetry.py` (`extract_context_from_traceparent`) to read
   from the new `traceparent` column instead of `trace_id`.

Tracked in code with `TODO: Phase 2` comments in:
- `backend/app/telemetry.py` → `get_traceparent()`
- `backend/app/coordinator/service.py` → `_create_attempt()`

---

### W-2 · Trace divergence for `context_loading_started` / `worker_claimed_attempt`

**Current state:** The coordinator emits `context_loading_started` and
`worker_claimed_attempt` inside the `claim_attempt` transaction, which executes
outside the original `create_run` span. These two events carry a different
`trace_id` from the rest of the lifecycle.

**Impact:** A distributed trace viewer will show the lifecycle split across two
root spans rather than one coherent tree. No data is lost, but the trace is
not navigable end-to-end in a single view.

**Fix (Phase 2):**
The coordinator's claim endpoint should extract the incoming `traceparent`
header injected by the worker (already sent via `_trace_headers()`) and open
a child span under that context, then emit the two events within it. This
requires `FastAPIInstrumentor` to be configured to propagate context into
request handlers, or a thin middleware that calls `propagate.extract(request.headers)`
and stores the context in a context var for the handler to use.

---

### W-3 · Artifact storage is demo-grade

**Current state:** Artifacts store stdout/stderr as JSONB in Postgres under
a `memory://stdout/{attempt_id}` URI. There is no streaming, no size cap
enforcement at the storage layer, and no external object store.

**Impact:**
- Large outputs (> ~1 MB) bloat the Postgres row and are never cleaned up.
- No ability to stream artifact content to the dashboard — the full blob must
  be loaded into memory.
- `memory://` URI scheme is meaningless outside the current process.

**Fix (Phase 2):**
1. Replace the `memory://` backend with an S3 (`s3://`) or local MinIO backend.
2. Store only the S3 URI in the `artifacts` table; content lives in the object
   store.
3. The API's artifact download endpoint streams the S3 object rather than
   returning the full JSONB blob.
4. Add a TTL/lifecycle policy on the S3 bucket for automatic cleanup.
5. Update `coordinator/service.py` (`_create_artifact`) to call the new backend.

---

## Phase 2 Backlog (ordered by priority)

| # | Item | Dependency |
|---|------|------------|
| 1 | Split `attempts.trace_id` into `trace_id` + `traceparent` (W-1) | Alembic migration |
| 2 | Fix claim-path trace divergence (W-2) | OTel middleware |
| 3 | Replace `memory://` artifacts with S3/MinIO (W-3) | Infra: S3 bucket or MinIO container |
| 4 | Remove coordinator Docker socket mount; use ECS `run_task` API | AWS migration |
| 5 | Replace worker polling with ARQ + Redis queue | ElastiCache |
| 6 | Replace OTLP exporter with AWS X-Ray | AWS migration |
| 7 | Add SSE endpoint for live dashboard event streaming | Frontend update |
| 8 | Bedrock LLM integration in `observer/summarizer.py` | AWS Bedrock access |

See `infra/aws/notes.md` for the full AWS target architecture.
