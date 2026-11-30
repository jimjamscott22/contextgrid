import { expect, it } from "vitest";
import type { GraphData, GraphNode, ProjectStatus } from "./api/types";
import { filterGraph, layoutGraphNodes } from "./graphLayout";

const statuses: ProjectStatus[] = ["active", "idea", "paused", "archived"];
const nodes = (count: number): GraphNode[] => Array.from({ length: count }, (_, i) => ({
  id: i + 1,
  label: "Duplicate long project label ".repeat(5),
  status: statuses[i % statuses.length],
  project_type: null,
  primary_language: null,
}));

it.each([0, 1, 24, 100])("places %i nodes deterministically in status columns", (count) => {
  const input = nodes(count);
  const positions = layoutGraphNodes(input);
  expect(positions.size).toBe(count);
  expect(layoutGraphNodes([...input].reverse())).toEqual(positions);
  expect(new Set([...positions.values()].map(({ x, y }) => `${x},${y}`)).size).toBe(count);
  input.forEach(({ id, status }, index) => {
    expect(positions.get(String(id))).toEqual({ x: statuses.indexOf(status) * 292, y: Math.floor(index / 4) * 112 });
  });
});

it("filters a cyclic graph with disconnected nodes without dangling edges", () => {
  const data: GraphData = {
    nodes: nodes(5),
    edges: [
      { source: 1, target: 2, relationship_type: "depends_on", is_inferred: false },
      { source: 2, target: 1, relationship_type: "part_of", is_inferred: false },
      { source: 1, target: 5, relationship_type: "related_to", is_inferred: true },
    ],
  };
  expect(layoutGraphNodes(data.nodes).size).toBe(5);
  const filtered = filterGraph(data, "  dUpLiCaTe  ", "active");
  expect(filtered.nodes.map(({ id }) => id)).toEqual([1, 5]);
  expect(filtered.edges).toEqual([data.edges[2]]);
  expect(filterGraph(data, "missing", "all")).toEqual({ nodes: [], edges: [] });
  expect(filterGraph(data, "", "all")).toEqual(data);
});
