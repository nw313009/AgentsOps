import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";
import { ArrowLeft, Loader2, XCircle } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import ArtifactsPanel from "../components/ArtifactsPanel";
import AttemptTimeline from "../components/TaskTimeline";
import ContextPanel from "../components/ContextPanel";
import EventTimeline from "../components/EventTimeline";
import ObserverPanel from "../components/ObserverPanel";

const STATUS_BADGE: Record<string, string> = {
  pending: "bg-gray-700 text-gray-300",
  queued: "bg-yellow-900 text-yellow-300",
  context_loading: "bg-amber-900 text-amber-300",
  running: "bg-blue-900 text-blue-300",
  succeeded: "bg-green-900 text-green-300",
  failed: "bg-red-900 text-red-300",
  timed_out: "bg-orange-900 text-orange-300",
  cancelled: "bg-gray-700 text-gray-400",
  cancellation_requested: "bg-yellow-900 text-yellow-300",
};

const TERMINAL = new Set(["succeeded", "failed", "timed_out", "cancelled"]);

export default function RunDetail() {
  const { runId } = useParams<{ runId: string }>();
  const qc = useQueryClient();

  const isActive = (status?: string) => !!status && !TERMINAL.has(status);

  const { data: run, isLoading: runLoading } = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.getRun(runId!),
    refetchInterval: (q) => (isActive(q.state.data?.status) ? 3_000 : false),
    enabled: !!runId,
  });

  const { data: attempts } = useQuery({
    queryKey: ["attempts", runId],
    queryFn: () => api.listAttempts(runId!),
    refetchInterval: () => (isActive(run?.status) ? 3_000 : false),
    enabled: !!runId,
  });

  const { data: events } = useQuery({
    queryKey: ["events", runId],
    queryFn: () => api.listEvents(runId!),
    refetchInterval: () => (isActive(run?.status) ? 3_000 : false),
    enabled: !!runId,
  });

  const { data: artifacts } = useQuery({
    queryKey: ["artifacts", runId],
    queryFn: () => api.listArtifacts(runId!),
    refetchInterval: () => (isActive(run?.status) ? 5_000 : false),
    enabled: !!runId,
  });

  const cancelMut = useMutation({
    mutationFn: () => api.cancelRun(runId!),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["run", runId] });
    },
  });

  if (runLoading) {
    return (
      <div className="flex justify-center py-12">
        <Loader2 className="animate-spin text-gray-500" size={24} />
      </div>
    );
  }

  if (!run) return <p className="text-red-400">Run not found.</p>;

  const badge = STATUS_BADGE[run.status] ?? STATUS_BADGE.pending;

  return (
    <div className="space-y-6">
      {/* Back + header */}
      <div>
        <Link
          to="/"
          className="mb-4 inline-flex items-center gap-1 text-sm text-gray-400 hover:text-white transition-colors"
        >
          <ArrowLeft size={14} />
          All Runs
        </Link>

        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-bold text-white">{run.task_type}</h1>
              <span className={`rounded px-2.5 py-1 text-sm font-semibold ${badge}`}>
                {run.status}
              </span>
            </div>
            <p className="mt-1 text-sm text-gray-500 font-mono">{run.id}</p>
            <p className="mt-0.5 text-xs text-gray-500">
              Created {formatDistanceToNow(new Date(run.created_at), { addSuffix: true })}
            </p>
          </div>

          {isActive(run.status) && (
            <button
              onClick={() => cancelMut.mutate()}
              disabled={cancelMut.isPending}
              className="flex items-center gap-2 rounded-lg bg-red-900/60 px-4 py-2 text-sm
                         text-red-300 hover:bg-red-800 transition-colors disabled:opacity-50"
            >
              <XCircle size={14} />
              Cancel Run
            </button>
          )}
        </div>
      </div>

      {/* Attempts */}
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-400">
          Attempts
        </h2>
        <AttemptTimeline attempts={attempts?.items ?? []} />
      </section>

      {/* Artifacts (stdout/stderr) */}
      <section>
        <ArtifactsPanel artifacts={artifacts?.items ?? []} />
      </section>

      {/* Context */}
      <section>
        <ContextPanel runId={run.id} />
      </section>

      {/* Observer */}
      {run && TERMINAL.has(run.status) && (
        <section>
          <ObserverPanel runId={run.id} />
        </section>
      )}

      {/* Event log */}
      {events && events.items.length > 0 && (
        <section>
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-400">
            Event Log ({events.total})
          </h2>
          <EventTimeline events={events.items} />
        </section>
      )}

      {/* Run result summary */}
      {run.final_result_summary && (
        <section>
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-400">
            Result Summary
          </h2>
          <pre className="rounded-lg border border-gray-800 bg-gray-900 p-4 text-xs text-gray-300 overflow-auto max-h-40">
            {JSON.stringify(run.final_result_summary, null, 2)}
          </pre>
        </section>
      )}
    </div>
  );
}
