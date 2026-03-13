import { differenceInMilliseconds, formatDistanceToNow } from "date-fns";
import type { Attempt } from "../api/client";

const STATUS_DOT: Record<string, string> = {
  pending: "bg-gray-500",
  queued: "bg-yellow-400",
  starting: "bg-amber-400 animate-pulse",
  running: "bg-blue-400 animate-pulse",
  succeeded: "bg-green-400",
  failed: "bg-red-400",
  timed_out: "bg-orange-400",
  cancelled: "bg-gray-400",
  cancellation_requested: "bg-yellow-400 animate-pulse",
};

const STATUS_BORDER: Record<string, string> = {
  pending: "border-gray-700",
  queued: "border-yellow-800",
  starting: "border-amber-800",
  running: "border-blue-800",
  succeeded: "border-green-800",
  failed: "border-red-800",
  timed_out: "border-orange-800",
  cancelled: "border-gray-700",
  cancellation_requested: "border-yellow-800",
};

function duration(a: Attempt): string {
  if (!a.started_at) return "\u2014";
  const end = a.finished_at ? new Date(a.finished_at) : new Date();
  const ms = differenceInMilliseconds(end, new Date(a.started_at));
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export default function AttemptTimeline({ attempts }: { attempts: Attempt[] }) {
  if (attempts.length === 0) {
    return <p className="text-sm text-gray-500">No attempts yet.</p>;
  }

  return (
    <ol className="space-y-3">
      {attempts.map((a) => (
        <li
          key={a.id}
          className={`rounded-lg border bg-gray-900 px-4 py-3 ${STATUS_BORDER[a.status] ?? STATUS_BORDER.pending}`}
        >
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-2 min-w-0">
              <span className={`h-2 w-2 shrink-0 rounded-full ${STATUS_DOT[a.status] ?? STATUS_DOT.pending}`} />
              <span className="font-mono text-sm text-white">
                Attempt #{a.attempt_number}
              </span>
              {a.worker_id && (
                <span className="text-xs text-gray-500">
                  ({a.worker_id})
                </span>
              )}
            </div>
            <div className="flex items-center gap-3 shrink-0 text-xs text-gray-400">
              <span>{duration(a)}</span>
              <span className="capitalize">{a.status}</span>
              {a.exit_code !== null && (
                <span className={a.exit_code === 0 ? "text-green-400" : "text-red-400"}>
                  exit {a.exit_code}
                </span>
              )}
            </div>
          </div>

          {a.started_at && (
            <p className="mt-1 text-xs text-gray-500 pl-4">
              Started {formatDistanceToNow(new Date(a.started_at), { addSuffix: true })}
            </p>
          )}

          {a.failure_summary && (
            <p className="mt-2 ml-4 text-xs text-red-300 bg-gray-950 rounded p-2">
              {a.failure_summary}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}
