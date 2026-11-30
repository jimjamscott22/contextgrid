import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import ReactFlow, { Background, Controls, MiniMap, ReactFlowProvider, type Node } from "reactflow";
import { DiagramFrame } from "@/components/diagrams/DiagramFrame";
import { GraphProjectList } from "@/components/diagrams/GraphProjectList";
import { GraphViewportControls } from "@/components/diagrams/GraphViewportControls";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/Empty";
import { api } from "@/lib/api/endpoints";
import { qk } from "@/lib/api/keys";
import type { GraphData, ProjectStatus } from "@/lib/api/types";
import { relationshipEdge } from "@/lib/graphEdges";
import { EMPTY_GRAPH_FILTERS, filterGraph, layoutGraphNodes } from "@/lib/graphLayout";

const statusColors: Record<ProjectStatus, string> = {
  idea: "#F59E0B",
  active: "#10B981",
  paused: "#A855F7",
  archived: "#9CA3AF",
};

function ProjectGraph({ data }: { data: GraphData }) {
  const navigate = useNavigate();
  const [filters, setFilters] = useState(EMPTY_GRAPH_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const positions = useMemo(() => layoutGraphNodes(data.nodes), [data.nodes]);
  const visible = useMemo(() => filterGraph(data, filters.search, filters.status), [data, filters]);
  const nodes = useMemo(() => visible.nodes.map((node): Node => ({
    id: String(node.id),
    position: positions.get(String(node.id))!,
    data: { label: <span className="diagram-node-label" title={node.label}>{node.label}</span> },
    style: {
      background: "var(--color-surface)",
      color: "var(--color-fg)",
      border: `2px solid ${statusColors[node.status]}`,
      borderRadius: 8,
      padding: "8px 12px",
      width: 260,
      fontSize: 14,
      fontWeight: 500,
    },
  })), [visible.nodes, positions]);
  const edges = useMemo(() => visible.edges.map(relationshipEdge), [visible.edges]);
  const displayedSelection = nodes.some(({ id }) => id === selectedId) ? selectedId : null;

  return (
    <DiagramFrame title="Project relationships">
      <ReactFlowProvider>
        <div className="diagram-layout">
          <div className="min-w-0 space-y-2">
            <GraphViewportControls
              fitKey={JSON.stringify([filters, nodes.map(({ id }) => id)])}
              selectedId={displayedSelection}
            />
            <div role="region" aria-label="Project graph canvas" className="diagram-canvas">
              <ReactFlow
                nodes={nodes}
                edges={edges}
                onNodeClick={(_, node) => navigate(`/projects/${node.id}`)}
                minZoom={0.05}
                maxZoom={2}
                proOptions={{ hideAttribution: true }}
              >
                <Background gap={20} />
                <MiniMap className="diagram-minimap" pannable zoomable />
                <Controls showFitView={false} showInteractive={false} />
              </ReactFlow>
            </div>
          </div>
          <GraphProjectList
            data={data}
            onSelect={setSelectedId}
            selectedId={displayedSelection}
            selectedAction={displayedSelection && <Link className="text-primary underline" to={`/projects/${displayedSelection}`}>Open project</Link>}
            filters={filters}
            onFiltersChange={setFilters}
          />
        </div>
      </ReactFlowProvider>
    </DiagramFrame>
  );
}

export default function Graph() {
  const { data, isLoading, error } = useQuery({
    queryKey: qk.graph,
    queryFn: api.graph,
  });

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Graph</h1>
        <p className="mt-1 text-fg-soft">
          Project relationships and inferred connections via shared tags.
        </p>
      </div>
      {isLoading && <LoadingState />}
      {error && <ErrorState error={error} />}
      {data && data.nodes.length === 0 && (
        <EmptyState
          title="No projects to graph yet"
          description="Add projects and relationships to see them visualized here."
        />
      )}
      {data && data.nodes.length > 0 && <ProjectGraph data={data} />}
    </div>
  );
}
