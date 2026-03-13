import type { RunEvent } from "../api/client";

const SEVERITY_STYLES: Record<string, string> = {
  info: "text-gray-400",
  warning: "text-yellow-400",
  error: "text-red-400",
};

const SOURCE_STYLES: Record<string, string> = {
  coordinator: "text-blue-400",
  worker: "text-green-400",
  sandbox: "text-purple-400",
  coordinator_reaper: "text-orange-400",
  coordinator_startup: "text-amber-400",
};

export default function EventTimeline({ events }: { events: RunEvent[] }) {
  if (events.length === 0) {
    return <p className="text-sm text-gray-500">No events recorded.</p>;
  }

  return (
    <div className="rounded-lg border border-gray-800 bg-gray-900 overflow-hidden">
      <table className="w-full text-xs">
        <thead>
          <tr className="border-b border-gray-800 text-gray-500">
            <th className="px-4 py-2 text-left font-medium">Time</th>
            <th className="px-4 py-2 text-left font-medium">Source</th>
            <th className="px-4 py-2 text-left font-medium">Event</th>
            <th className="px-4 py-2 text-left font-medium">Payload</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id} className="border-b border-gray-800/50 hover:bg-gray-800/40">
              <td className="px-4 py-2 font-mono text-gray-500 whitespace-nowrap">
                {new Date(e.created_at).toLocaleTimeString()}
              </td>
              <td className={`px-4 py-2 font-mono whitespace-nowrap ${SOURCE_STYLES[e.event_source] ?? "text-gray-400"}`}>
                {e.event_source}
              </td>
              <td className={`px-4 py-2 font-mono whitespace-nowrap ${SEVERITY_STYLES[e.severity] ?? "text-gray-400"}`}>
                {e.event_type}
              </td>
              <td className="px-4 py-2 text-gray-400 max-w-xs truncate">
                {e.payload_json ? JSON.stringify(e.payload_json) : "\u2014"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
