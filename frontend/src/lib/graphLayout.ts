import type { GraphData, GraphNode, ProjectStatus } from "@/lib/api/types";

export const GRAPH_STATUS_ORDER: readonly ProjectStatus[] = ["active", "idea", "paused", "archived"];

export interface GraphFilters {
  search: string;
  status: ProjectStatus | "all";
}

export const EMPTY_GRAPH_FILTERS: GraphFilters = { search: "", status: "all" };

export function layoutGraphNodes(nodes: GraphNode[]): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  GRAPH_STATUS_ORDER.forEach((status, column) => {
    nodes.filter((node) => node.status === status)
      .sort((a, b) => a.label.localeCompare(b.label) || a.id - b.id)
      .forEach(({ id }, row) => positions.set(String(id), { x: column * 292, y: row * 112 }));
  });
  return positions;
}

export function filterGraphNodes<T extends { label: string; status?: string }>(
  nodes: T[],
  { search, status }: GraphFilters,
): T[] {
  const match = search.trim().toLowerCase();
  return nodes.filter((node) =>
    (status === "all" || node.status === status) && node.label.toLowerCase().includes(match),
  );
}

export function filterGraph(data: GraphData, search: string, status: GraphFilters["status"]): GraphData {
  const nodes = filterGraphNodes(data.nodes, { search, status });
  const ids = new Set(nodes.map(({ id }) => id));
  return {
    nodes,
    edges: data.edges.filter(({ source, target }) => ids.has(source) && ids.has(target)),
  };
}
