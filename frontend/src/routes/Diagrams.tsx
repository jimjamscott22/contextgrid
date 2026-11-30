import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api/endpoints";
import { qk } from "@/lib/api/keys";
import { DiagramFrame } from "@/components/diagrams/DiagramFrame";
import { LoadingState, ErrorState, EmptyState } from "@/components/ui/Empty";
import { Mermaid } from "@/components/Mermaid";
import { InteractiveMindmap } from "@/components/project/InteractiveMindmap";
import { Button } from "@/components/ui/Button";
import { Move, FileCode } from "lucide-react";

export default function Diagrams() {
  const [viewMode, setViewMode] = useState<"interactive" | "mermaid">("interactive");

  const [mermaidVisited, setMermaidVisited] = useState(false);

  const mermaidQuery = useQuery({
    queryKey: qk.overviewMermaid,
    queryFn: api.overviewMermaid,
    enabled: mermaidVisited,
  });

  const graphQuery = useQuery({
    queryKey: qk.graph,
    queryFn: api.graph,
  });

  const chart = mermaidQuery.data?.diagram.trim();
  // The overview endpoint returns a root-only mindmap for an empty workspace.
  const hasChart = chart && !(
    mermaidQuery.data?.diagram_type === "mindmap" && /^mindmap\s+root\(\(ContextGrid\)\)$/.test(chart)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Diagrams &amp; Workspace Mindmap</h1>
          <p className="mt-1 text-fg-soft">
            Interactive, editable node diagram and auto-generated mindmap overview.
          </p>
        </div>

        {/* View Mode Switcher */}
        <div className="inline-flex rounded-lg border border-border bg-surface-alt p-1 shadow-sm">
          <button
            aria-pressed={viewMode === "interactive"}
            onClick={() => setViewMode("interactive")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-all ${
              viewMode === "interactive"
                ? "bg-surface text-primary shadow-sm"
                : "text-fg-soft hover:text-fg"
            }`}
          >
            <Move size={14} /> Interactive Studio
          </button>
          <button
            aria-pressed={viewMode === "mermaid"}
            onClick={() => {
              setMermaidVisited(true);
              setViewMode("mermaid");
            }}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-all ${
              viewMode === "mermaid"
                ? "bg-surface text-primary shadow-sm"
                : "text-fg-soft hover:text-fg"
            }`}
          >
            <FileCode size={14} /> Static Mermaid
          </button>
        </div>
      </div>

      <div>
        {/* Retain measurable canvas dimensions while the studio is inactive. */}
        <section
          aria-label="Interactive Studio"
          aria-hidden={viewMode !== "interactive"}
          className={viewMode !== "interactive" ? "invisible h-0 overflow-hidden" : undefined}
        >
          {graphQuery.isPending && !graphQuery.error && <LoadingState label="Loading studio…" />}
          {graphQuery.error && (
            <div className="mb-3 space-y-2">
              <ErrorState error={graphQuery.error} />
              <Button variant="outline" onClick={() => void graphQuery.refetch()} disabled={graphQuery.isFetching}>Retry</Button>
            </div>
          )}
          {graphQuery.data && (
            <InteractiveMindmap initialData={graphQuery.data} />
          )}
        </section>

        {viewMode === "mermaid" && (
          <section aria-label="Static Mermaid">
            {mermaidQuery.isPending && !mermaidQuery.error && <LoadingState label="Loading Mermaid…" />}
            {mermaidQuery.error && (
              <div className="mb-3 space-y-2">
                <ErrorState error={mermaidQuery.error} />
                <Button variant="outline" onClick={() => void mermaidQuery.refetch()} disabled={mermaidQuery.isFetching}>Retry</Button>
              </div>
            )}
            {mermaidQuery.data && (
              hasChart ? (
                <DiagramFrame title={`Workspace overview (${mermaidQuery.data.diagram_type})`}>
                  <Mermaid chart={mermaidQuery.data.diagram} />
                  <details>
                    <summary className="cursor-pointer text-sm text-fg-soft">Show source</summary>
                    <pre className="mt-2 overflow-x-auto rounded-md bg-surface-alt p-3 text-xs">
                      {mermaidQuery.data.diagram}
                    </pre>
                  </details>
                </DiagramFrame>
              ) : <EmptyState title="No Mermaid diagram yet" description="Add projects to generate a workspace overview." />
            )}
          </section>
        )}
      </div>
    </div>
  );
}
