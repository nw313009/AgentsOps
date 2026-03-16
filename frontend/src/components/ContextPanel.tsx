import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";

export default function ContextPanel({ runId }: { runId: string }) {
  const [rawOpen, setRawOpen] = useState(false);

  const { data: pack, isError } = useQuery({
    queryKey: ["context-pack", runId],
    queryFn: () => api.getContextPack(runId),
    retry: false,
  });

  if (isError || !pack) {
    return (
      <div className="rounded-lg border border-gray-700 bg-gray-900 p-4">
        <h3 className="mb-3 text-sm font-semibold text-gray-300 uppercase tracking-wide">
          Context Pack
        </h3>
        <p className="text-sm text-gray-500">No context pack for this run.</p>
      </div>
    );
  }

  const ctx = pack.context_json;

  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 p-4 space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wide">
          Context Pack
        </h3>
        <span className="text-[10px] text-gray-600">
          v{pack.pack_version} &middot; {pack.selector_version}
        </span>
      </div>

      {pack.summary_text && (
        <p className="text-sm text-gray-400 italic">{pack.summary_text}</p>
      )}

      {/* Pinned Constraints */}
      {ctx.pinned_constraints.length > 0 && (
        <Section title="Pinned Constraints">
          {ctx.pinned_constraints.map((c, i) => (
            <MemoryCard key={i} item={c} />
          ))}
        </Section>
      )}

      {/* Project Facts */}
      {ctx.relevant_project_facts.length > 0 && (
        <Section title="Project Facts">
          {ctx.relevant_project_facts.map((f, i) => (
            <MemoryCard key={i} item={f} />
          ))}
        </Section>
      )}

      {/* Operational Lessons */}
      {ctx.relevant_operational_lessons.length > 0 && (
        <Section title="Operational Lessons">
          {ctx.relevant_operational_lessons.map((l, i) => (
            <MemoryCard key={i} item={l} />
          ))}
        </Section>
      )}

      {/* Prior Run Refs */}
      {ctx.prior_run_refs.length > 0 && (
        <Section title="Prior Runs">
          {ctx.prior_run_refs.map((r, i) => (
            <RefCard key={i} kind={r.kind} ref_id={r.ref} note={r.note} />
          ))}
        </Section>
      )}

      {/* Observer Refs */}
      {ctx.observer_refs.length > 0 && (
        <Section title="Observer Refs">
          {ctx.observer_refs.map((r, i) => (
            <RefCard key={i} kind={r.kind} ref_id={r.ref} note={r.note} />
          ))}
        </Section>
      )}

      {/* Assembly Notes */}
      {ctx.assembly_notes.length > 0 && (
        <div className="space-y-1">
          {ctx.assembly_notes.map((n, i) => (
            <p
              key={i}
              className={`text-xs ${
                n.kind === "warning"
                  ? "text-yellow-400"
                  : n.kind === "error"
                    ? "text-red-400"
                    : "text-gray-500"
              }`}
            >
              [{n.kind}] {n.message}
            </p>
          ))}
        </div>
      )}

      {/* Raw JSON (collapsible) */}
      <div>
        <button
          onClick={() => setRawOpen(!rawOpen)}
          className="flex items-center gap-1 text-xs text-gray-400 hover:text-white transition-colors"
        >
          {rawOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
          Raw JSON
        </button>
        {rawOpen && (
          <pre className="mt-2 rounded border border-gray-800 bg-gray-950 p-3 text-[10px] text-gray-400 overflow-auto max-h-60">
            {JSON.stringify(ctx, null, 2)}
          </pre>
        )}
      </div>
    </div>
  );
}

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <span className="text-xs text-gray-500 uppercase tracking-wide">
        {title}
      </span>
      <div className="mt-1 space-y-1.5">{children}</div>
    </div>
  );
}

function MemoryCard({ item }: { item: Record<string, unknown> }) {
  const key = item.key as string | undefined;
  const text = item.text as string | undefined;
  return (
    <div className="rounded border border-gray-800 bg-gray-950 px-3 py-2 text-xs">
      {key && (
        <span className="text-gray-500 font-mono">{key}</span>
      )}
      {text && (
        <p className="text-gray-300 mt-0.5">{text}</p>
      )}
    </div>
  );
}

function RefCard({
  kind,
  ref_id,
  note,
}: {
  kind: string;
  ref_id: string;
  note: string;
}) {
  return (
    <div className="rounded border border-gray-800 bg-gray-950 px-3 py-2 text-xs">
      <span className="text-gray-500 font-mono">[{kind}]</span>{" "}
      <span className="text-gray-400 font-mono">{ref_id.slice(0, 8)}...</span>
      <p className="text-gray-300 mt-0.5">{note}</p>
    </div>
  );
}
