import { MarkerType, type Edge } from "reactflow";
import type { GraphEdge, RelationshipType } from "@/lib/api/types";

const relationshipLabels: Record<RelationshipType, string> = {
  depends_on: "Depends on",
  part_of: "Part of",
  related_to: "Related to",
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
