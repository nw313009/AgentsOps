import { formatDistanceToNow } from "date-fns";
import { useNavigate } from "react-router-dom";
import type { Run } from "../api/client";

const STATUS_STYLES: Record<string, string> = {
  pending: "bg-gray-700 text-gray-300",
  queued: "bg-yellow-900 text-yellow-300",
  context_loading: "bg-amber-900 text-amber-300",
  running: "bg-blue-900 text-blue-300 animate-pulse",
  succeeded: "bg-green-900 text-green-300",
  failed: "bg-red-900 text-red-300",
  timed_out: "bg-orange-900 text-orange-300",
  cancelled: "bg-gray-700 text-gray-400",
  cancellation_requested: "bg-yellow-900 text-yellow-300",
};

export default function RunCard({ run }: { run: Run }) {
  const navigate = useNavigate();
  const badge = STATUS_STYLES[run.status] ?? STATUS_STYLES.pending;

  return (
    <button
      onClick={() => navigate(`/runs/${run.id}`)}
      className="w-full text-left rounded-lg border border-gray-800 bg-gray-900 px-5 py-4
                 hover:border-indigo-700 hover:bg-gray-800/80 transition-colors"
    >
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0">
          <span className="font-medium text-white truncate block">
            {run.task_type}
          </span>
          {run.user_input && (run.user_input as Record<string, unknown>).code && (
            <span className="text-xs text-gray-500 truncate block mt-0.5">
              {String((run.user_input as Record<string, unknown>).code).slice(0, 80)}...
            </span>
          )}
        </div>
        <span className={`shrink-0 rounded px-2 py-0.5 text-xs font-semibold ${badge}`}>
          {run.status}
        </span>
      </div>
      <div className="mt-2 flex items-center gap-3 text-xs text-gray-500">
        <span className="font-mono">{run.id.slice(0, 8)}</span>
        <span>·</span>
        <span>{formatDistanceToNow(new Date(run.created_at), { addSuffix: true })}</span>
        <span>·</span>
        <span>max {run.max_attempts} attempts</span>
      </div>
    </button>
  );
}
