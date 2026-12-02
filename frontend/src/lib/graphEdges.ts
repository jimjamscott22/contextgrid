import { MarkerType, type Edge } from "reactflow";
import type { GraphEdge } from "@/lib/api/types";

const relationshipLabels: Record<GraphEdge["relationship_type"], string> = {
  depends_on: "Depends on",
  part_of: "Part of",
  related_to: "Related to",
  same_language: "Same language",
  shared_tags: "Shared tags",
};

export function relationshipEdge(edge: GraphEdge, index: number): Edge {
  const color = edge.is_inferred ? "#94A3B8" : "#60A5FA";
  return {
    id: `e-${index}-${edge.source}-${edge.target}`,
    source: String(edge.source),
    target: String(edge.target),
    label: relationshipLabels[edge.relationship_type],
    type: "smoothstep",
    markerEnd: { type: MarkerType.ArrowClosed, color },
    style: { stroke: color, strokeWidth: 2, strokeDasharray: edge.is_inferred ? "5 4" : undefined },
  };
}

export function restoreLegacyRelationshipLabels(edges: Edge[], current: GraphEdge[]): Edge[] {
  const byPair = new Map<string, GraphEdge | null>();
  for (const relationship of current) {
    const pair = `${relationship.source}-${relationship.target}`;
    byPair.set(pair, byPair.has(pair) ? null : relationship);
  }

  return edges.map((edge) => {
    const pair = `${edge.source}-${edge.target}`;
    const relationship = byPair.get(pair);
    // Only the old generator used e-<index>-<source>-<target>. A pair can
    // have several relationship types, so only restore unambiguous matches.
    const generated = /^e-\d+-\d+-\d+$/.test(edge.id) && edge.id.endsWith(`-${pair}`);
    if (edge.label !== undefined || !generated || !relationship) return edge;

    const { label, style, markerEnd } = relationshipEdge(relationship, 0);
    return { ...edge, label, style, markerEnd, animated: false };
  });
}
