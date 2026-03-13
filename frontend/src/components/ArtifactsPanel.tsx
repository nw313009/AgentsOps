import type { Artifact } from "../api/client";

export default function ArtifactsPanel({ artifacts }: { artifacts: Artifact[] }) {
  if (artifacts.length === 0) {
    return (
      <div className="rounded-lg border border-gray-700 bg-gray-900 p-4">
        <h3 className="mb-2 text-sm font-semibold text-gray-300 uppercase tracking-wide">
          Artifacts
        </h3>
        <p className="text-sm text-gray-500">No artifacts for this run.</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 p-4">
      <h3 className="mb-3 text-sm font-semibold text-gray-300 uppercase tracking-wide">
        Artifacts ({artifacts.length})
      </h3>
      <div className="space-y-3">
        {artifacts.map((a) => (
          <div key={a.id} className="rounded border border-gray-800 bg-gray-950 p-3">
            <div className="flex items-center justify-between gap-2 mb-1">
              <span className="text-sm font-mono text-indigo-300">{a.artifact_type}</span>
              <span className="text-xs text-gray-500 font-mono">{a.id.slice(0, 8)}</span>
            </div>
            {a.metadata_json && typeof a.metadata_json.content === "string" && (
              <pre className="mt-2 max-h-60 overflow-auto text-xs text-gray-300 whitespace-pre-wrap">
                {a.metadata_json.content as string}
              </pre>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
