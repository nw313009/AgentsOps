const BASE = "/v1";

// ── Types ────────────────────────────────────────────────────────────────────

export interface Run {
  id: string;
  task_type: string;
  user_input: Record<string, unknown> | null;
  status: string;
  max_attempts: number;
  current_attempt_id: string | null;
  created_at: string;
  updated_at: string;
  cancellation_requested_at: string | null;
  final_result_summary: Record<string, unknown> | null;
}

export interface RunList {
  items: Run[];
  total: number;
}

export interface Attempt {
  id: string;
  run_id: string;
  attempt_number: number;
  status: string;
  worker_id: string | null;
  sandbox_container_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  last_heartbeat_at: string | null;
  timeout_seconds: number;
  exit_code: number | null;
  failure_reason_code: string | null;
  failure_summary: string | null;
  trace_id: string | null;
}

export interface AttemptList {
  items: Attempt[];
  total: number;
}

export interface RunEvent {
  id: number;
  run_id: string;
  attempt_id: string | null;
  event_type: string;
  event_source: string;
  severity: string;
  payload_json: Record<string, unknown> | null;
  created_at: string;
  trace_id: string | null;
  span_id: string | null;
}

export interface EventList {
  items: RunEvent[];
  total: number;
}

export interface Artifact {
  id: string;
  run_id: string;
  attempt_id: string | null;
  artifact_type: string;
  uri_or_path: string;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

export interface ArtifactList {
  items: Artifact[];
  total: number;
}

export interface ContextPack {
  id: string;
  run_id: string;
  pack_version: number;
  selector_version: string;
  summary_text: string | null;
  context_json: {
    pinned_constraints: Array<Record<string, unknown>>;
    relevant_project_facts: Array<Record<string, unknown>>;
    relevant_operational_lessons: Array<Record<string, unknown>>;
    prior_run_refs: Array<{ kind: string; ref: string; note: string }>;
    observer_refs: Array<{ kind: string; ref: string; note: string }>;
    assembly_notes: Array<{ kind: string; message: string }>;
  };
  created_at: string;
  updated_at: string;
}

export interface MemoryItem {
  id: string;
  memory_type: string;
  scope: string;
  key: string;
  value_json: Record<string, unknown>;
  priority: number;
  source_run_id: string | null;
  source_observer_report_id: string | null;
  is_pinned: boolean;
  created_at: string;
  updated_at: string;
}

export interface MemoryItemList {
  items: MemoryItem[];
  total: number;
}

export interface ObserverReport {
  id: string;
  run_id: string;
  attempt_id: string | null;
  report_version: number;
  classifier_version: string;
  terminal_run_status: string;
  terminal_attempt_status: string | null;
  health_status: string;
  failure_category: string;
  root_cause_summary: string;
  recommended_action: string;
  confidence: string;
  evidence_json: Array<{
    kind: string;
    ref: string;
    note: string;
  }>;
  created_at: string;
  updated_at: string;
}

// ── HTTP helper ──────────────────────────────────────────────────────────────

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// ── API methods ──────────────────────────────────────────────────────────────

export const api = {
  // Runs
  listRuns: (offset = 0, limit = 50, status?: string) => {
    let path = `/runs?offset=${offset}&limit=${limit}`;
    if (status) path += `&status=${status}`;
    return request<RunList>(path);
  },
  getRun: (id: string) => request<Run>(`/runs/${id}`),
  createRun: (taskType: string, userInput?: Record<string, unknown>, maxAttempts = 3, timeoutSeconds = 300) =>
    request<Run>("/runs", {
      method: "POST",
      body: JSON.stringify({
        task_type: taskType,
        user_input: userInput ?? {},
        max_attempts: maxAttempts,
        timeout_seconds: timeoutSeconds,
      }),
    }),
  cancelRun: (id: string) =>
    request<Run>(`/runs/${id}/cancel`, { method: "POST" }),

  // Attempts
  listAttempts: (runId: string) => request<AttemptList>(`/runs/${runId}/attempts`),
  getAttempt: (id: string) => request<Attempt>(`/attempts/${id}`),

  // Events
  listEvents: (runId: string) => request<EventList>(`/runs/${runId}/events`),

  // Artifacts
  listArtifacts: (runId: string) => request<ArtifactList>(`/runs/${runId}/artifacts`),
  getArtifact: (id: string) => request<Artifact>(`/artifacts/${id}`),

  // Observer
  getObserverReport: (runId: string) => request<ObserverReport>(`/runs/${runId}/observer-report`),
  rebuildObserverReport: (runId: string) =>
    request<ObserverReport>(`/runs/${runId}/observer-report/rebuild`, { method: "POST" }),

  // Context
  getContextPack: (runId: string) => request<ContextPack>(`/runs/${runId}/context-pack`),
  listMemoryItems: (params?: { memory_type?: string; is_pinned?: boolean; scope?: string; limit?: number; offset?: number }) => {
    const sp = new URLSearchParams();
    if (params?.memory_type) sp.set("memory_type", params.memory_type);
    if (params?.is_pinned !== undefined) sp.set("is_pinned", String(params.is_pinned));
    if (params?.scope) sp.set("scope", params.scope);
    if (params?.limit !== undefined) sp.set("limit", String(params.limit));
    if (params?.offset !== undefined) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return request<MemoryItemList>(`/memory-items${qs ? `?${qs}` : ""}`);
  },
};
