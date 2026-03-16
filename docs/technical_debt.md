# Technical Debt Registry

Items tracked here represent known compromises in the current implementation.
Each entry documents why the debt exists, its risk, and when it should be addressed.

---

## 1. attempts.trace_id overload

- **Item**: The `attempts.trace_id` column stores a full W3C traceparent string (e.g., `00-<trace_id>-<span_id>-01`) instead of a plain 32-hex trace ID.
- **Why it exists**: Phase 1 needed trace propagation quickly. The traceparent was stored directly rather than splitting into separate `trace_id` and `traceparent` columns.
- **Risk**: Downstream consumers expecting a plain trace ID will mis-parse the value. Joining on trace_id across services requires string extraction.
- **Blocking condition**: Requires a migration adding a `traceparent` column and backfilling existing rows.
- **When to revisit**: Phase 5 — unified trace consistency cleanup.
- **Target**: Phase 5 / backend team.

---

## 2. Demo-grade artifact storage

- **Item**: Artifacts are stored inline in `metadata_json.content` (JSONB) rather than in external blob storage.
- **Why it exists**: Phase 1 prioritized a working loop over durable storage. Storing stdout/stderr as JSON fields was the fastest path.
- **Risk**: Large outputs truncated at 50KB. No support for binary artifacts. JSONB storage is not cost-efficient for large payloads. DB bloat as usage grows.
- **Blocking condition**: Requires an external storage backend (S3, MinIO, or local filesystem) and a migration to reference URIs instead of inline content.
- **When to revisit**: When artifact size or volume becomes a bottleneck, or binary artifact support is needed.
- **Target**: Phase 6+ / infra team.

---

## 3. Local Docker socket dependence

- **Item**: Both the coordinator and worker mount `/var/run/docker.sock` to manage sandbox containers and perform reconciliation.
- **Why it exists**: Local development simplicity. Direct Docker API access avoids the complexity of a container orchestrator.
- **Risk**: Not portable to Kubernetes or any environment without a local Docker daemon. Security surface: any code with socket access has root-equivalent container control.
- **Blocking condition**: Requires a container orchestration abstraction layer (e.g., Kubernetes Jobs API, Nomad, or a dedicated sandbox service).
- **When to revisit**: Before any production or multi-node deployment.
- **Target**: Phase 6+ / platform team.

---

## 4. Trace consistency gaps

- **Item**: OpenTelemetry traces are propagated on the main coordinator-worker-sandbox path but not through observer analysis, context assembly, lesson derivation, or reaper/reconciler paths.
- **Why it exists**: Tracing was added to the critical execution path first. Background/async paths were deferred.
- **Risk**: Debugging observer/context/reaper issues requires manual log correlation. No end-to-end visibility for non-happy-path flows.
- **Blocking condition**: Requires instrumenting observer, context, reaper, and reconciler code paths with span creation and context propagation.
- **When to revisit**: Phase 5 — unified trace consistency cleanup.
- **Target**: Phase 5 / backend team.

---

## 5. Context not yet passed to worker

- **Item**: The context pack is assembled and persisted during `claim_attempt`, but its contents are not included in the claim response sent to the worker.
- **Why it exists**: Phase 3 focused on building, persisting, and displaying context. The worker integration (reading and using context in sandbox execution) was deferred.
- **Risk**: Context intelligence data exists but is not actionable by the worker. The full value of context assembly is not yet realized.
- **Blocking condition**: Requires extending the claim response schema and the worker's execution flow to consume context.
- **When to revisit**: When agent-level context consumption is implemented (likely Phase 6+).
- **Target**: Phase 6+ / agent team.

---

## 6. No retry logic for failed attempts

- **Item**: When an attempt fails, the run transitions directly to a terminal state. The `max_attempts` field exists on runs but retry scheduling is not implemented.
- **Why it exists**: Phase 1 implemented a single-attempt-per-run model to keep the lifecycle simple.
- **Risk**: Transient failures (network blips, OOM) cause permanent run failures that could be recovered with a retry.
- **Blocking condition**: Requires retry scheduling logic in the coordinator, with backoff and max-attempt enforcement.
- **When to revisit**: When reliability requirements increase or transient failure rates justify the complexity.
- **Target**: Phase 6+ / backend team.
