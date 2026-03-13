import type { RunEvent } from "../api/client";

export default function ObserverPanel({ events }: { events: RunEvent[] }) {
  const summary = [...events]
    .reverse()
    .find((e) => e.event_type === "observer_summary");

  const text =
    typeof summary?.payload_json?.summary_text === "string"
      ? summary.payload_json.summary_text
      : null;

  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 p-4">
      <h3 className="mb-3 text-sm font-semibold text-gray-300 uppercase tracking-wide">
        Observer Summary
      </h3>
      {text ? (
        <p className="text-sm text-gray-200 leading-relaxed">{text}</p>
      ) : (
        <div className="space-y-1">
          <p className="text-sm text-gray-500">
            Observer analysis not yet available for this run.
          </p>
          <p className="text-xs text-gray-600">
            Phase 2: LLM-generated run narrative will appear here.
          </p>
        </div>
      )}
    </div>
  );
}
