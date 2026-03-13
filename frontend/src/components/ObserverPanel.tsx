import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";

const HEALTH_BADGE: Record<string, string> = {
  healthy: "bg-green-900 text-green-300 border-green-700",
  warning: "bg-yellow-900 text-yellow-300 border-yellow-700",
  degraded: "bg-orange-900 text-orange-300 border-orange-700",
  failed: "bg-red-900 text-red-300 border-red-700",
};

const CONFIDENCE_BADGE: Record<string, string> = {
  low: "text-gray-500",
  medium: "text-yellow-400",
  high: "text-green-400",
};

function formatCategory(cat: string): string {
  return cat
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export default function ObserverPanel({ runId }: { runId: string }) {
  const [evidenceOpen, setEvidenceOpen] = useState(false);

  const { data: report, isError } = useQuery({
    queryKey: ["observer-report", runId],
    queryFn: () => api.getObserverReport(runId),
    retry: false,
  });

  if (isError || !report) {
    return (
      <div className="rounded-lg border border-gray-700 bg-gray-900 p-4">
        <h3 className="mb-3 text-sm font-semibold text-gray-300 uppercase tracking-wide">
          Observer Report
        </h3>
        <p className="text-sm text-gray-500">
          No observer report yet for this run.
        </p>
      </div>
    );
  }

  const healthCls =
    HEALTH_BADGE[report.health_status] ?? HEALTH_BADGE.failed;
  const confCls =
    CONFIDENCE_BADGE[report.confidence] ?? CONFIDENCE_BADGE.low;

  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 p-4 space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wide">
          Observer Report
        </h3>
        <div className="flex items-center gap-3">
          <span
            className={`rounded-full border px-3 py-0.5 text-xs font-semibold ${healthCls}`}
          >
            {report.health_status}
          </span>
          <span className={`text-xs font-medium ${confCls}`}>
            {report.confidence} confidence
          </span>
        </div>
      </div>

      {/* Category */}
      <div>
        <span className="text-xs text-gray-500 uppercase tracking-wide">
          Category
        </span>
        <p className="text-sm text-gray-200 font-medium mt-0.5">
          {formatCategory(report.failure_category)}
        </p>
      </div>

      {/* Root cause */}
      <div>
        <span className="text-xs text-gray-500 uppercase tracking-wide">
          Root Cause
        </span>
        <p className="text-sm text-gray-200 leading-relaxed mt-0.5">
          {report.root_cause_summary}
        </p>
      </div>

      {/* Recommended action */}
      <div>
        <span className="text-xs text-gray-500 uppercase tracking-wide">
          Recommended Action
        </span>
        <p className="text-sm text-gray-300 leading-relaxed mt-0.5">
          {report.recommended_action}
        </p>
      </div>

      {/* Evidence (collapsible) */}
      {report.evidence_json.length > 0 && (
        <div>
          <button
            onClick={() => setEvidenceOpen(!evidenceOpen)}
            className="flex items-center gap-1 text-xs text-gray-400 hover:text-white transition-colors"
          >
            {evidenceOpen ? (
              <ChevronDown size={12} />
            ) : (
              <ChevronRight size={12} />
            )}
            Evidence ({report.evidence_json.length})
          </button>
          {evidenceOpen && (
            <ul className="mt-2 space-y-1.5">
              {report.evidence_json.map((ev, i) => (
                <li
                  key={i}
                  className="rounded border border-gray-800 bg-gray-950 px-3 py-2 text-xs"
                >
                  <span className="text-gray-500 font-mono">[{ev.kind}]</span>{" "}
                  <span className="text-gray-400 font-mono">{ev.ref}</span>
                  <p className="text-gray-300 mt-0.5">{ev.note}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Meta */}
      <p className="text-[10px] text-gray-600">
        v{report.report_version} &middot; classifier{" "}
        {report.classifier_version}
      </p>
    </div>
  );
}
