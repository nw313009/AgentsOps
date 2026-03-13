import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, X } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import RunCard from "../components/RunCard";

const RUN_STATES = [
  "all", "pending", "queued", "context_loading", "running",
  "succeeded", "failed", "timed_out", "cancelled",
];

export default function Dashboard() {
  const qc = useQueryClient();
  const [showModal, setShowModal] = useState(false);
  const [code, setCode] = useState('print("Hello from AgentOps sandbox!")');
  const [statusFilter, setStatusFilter] = useState("all");

  const { data, isLoading, error } = useQuery({
    queryKey: ["runs", statusFilter],
    queryFn: () =>
      api.listRuns(0, 50, statusFilter === "all" ? undefined : statusFilter),
    refetchInterval: 5_000,
  });

  const create = useMutation({
    mutationFn: () => api.createRun("execute_code", { code }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["runs"] });
      setShowModal(false);
      setCode('print("Hello from AgentOps sandbox!")');
    },
  });

  return (
    <>
      {/* Header */}
      <div className="mb-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Runs</h1>
          {data && (
            <p className="text-sm text-gray-400 mt-0.5">{data.total} total</p>
          )}
        </div>
        <button
          onClick={() => setShowModal(true)}
          className="flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2
                     text-sm font-medium text-white hover:bg-indigo-500 transition-colors"
        >
          <Plus size={16} />
          New Run
        </button>
      </div>

      {/* State filter */}
      <div className="mb-4 flex flex-wrap gap-2">
        {RUN_STATES.map((s) => (
          <button
            key={s}
            onClick={() => setStatusFilter(s)}
            className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
              statusFilter === s
                ? "bg-indigo-600 text-white"
                : "bg-gray-800 text-gray-400 hover:bg-gray-700"
            }`}
          >
            {s}
          </button>
        ))}
      </div>

      {isLoading && (
        <div className="flex justify-center py-12">
          <Loader2 className="animate-spin text-gray-500" size={24} />
        </div>
      )}

      {error && (
        <p className="text-sm text-red-400">
          Failed to load runs: {(error as Error).message}
        </p>
      )}

      {data && data.items.length === 0 && (
        <div className="rounded-lg border border-dashed border-gray-700 p-12 text-center">
          <p className="text-gray-500">
            {statusFilter === "all"
              ? "No runs yet. Create one to get started."
              : `No runs with status "${statusFilter}".`}
          </p>
        </div>
      )}

      <div className="space-y-3">
        {data?.items.map((run) => <RunCard key={run.id} run={run} />)}
      </div>

      {/* New Run Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-lg rounded-xl border border-gray-700 bg-gray-900 p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">New Run</h2>
              <button onClick={() => setShowModal(false)} className="text-gray-400 hover:text-white">
                <X size={20} />
              </button>
            </div>

            <label className="block text-sm text-gray-400 mb-1">
              Code to execute in sandbox
            </label>
            <textarea
              value={code}
              onChange={(e) => setCode(e.target.value)}
              rows={10}
              className="mb-5 w-full rounded-lg border border-gray-700 bg-gray-800
                         px-3 py-2 font-mono text-sm text-green-300 placeholder-gray-500
                         focus:border-indigo-500 focus:outline-none resize-none"
            />

            {create.error && (
              <p className="mb-3 text-sm text-red-400">
                {(create.error as Error).message}
              </p>
            )}

            <div className="flex justify-end gap-3">
              <button
                onClick={() => setShowModal(false)}
                className="rounded-lg px-4 py-2 text-sm text-gray-400 hover:text-white transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => create.mutate()}
                disabled={create.isPending}
                className="flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2
                           text-sm font-medium text-white hover:bg-indigo-500
                           disabled:opacity-50 transition-colors"
              >
                {create.isPending && <Loader2 size={14} className="animate-spin" />}
                Submit Run
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
