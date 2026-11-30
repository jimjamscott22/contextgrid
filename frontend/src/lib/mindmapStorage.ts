import { MarkerType, type Edge, type Node } from "reactflow";
import { z } from "zod";
import type { CustomNodeData } from "@/components/project/EditableNode";

export const MINDMAP_STORAGE_KEY = "contextgrid_mindmap_layout_v1";

export interface MindmapSnapshot {
  nodes: Node<CustomNodeData>[];
  edges: Edge[];
}

const nodeSchema = z.object({
  id: z.string().min(1),
  type: z.literal("editableNode").optional(),
  position: z.object({ x: z.number().finite(), y: z.number().finite() }),
  data: z.object({
    label: z.string(),
    status: z.string().optional(),
    isHub: z.boolean().optional(),
    nodeType: z.enum(["hub", "project", "status", "tag", "custom"]).optional(),
    bgColor: z.string().optional(),
    borderColor: z.string().optional(),
    textColor: z.string().optional(),
  }),
});

const markerSchema = z.union([
  z.string(),
  z.object({ type: z.enum(MarkerType), color: z.string().optional() }),
]);

const edgeSchema = z.object({
  id: z.string().min(1),
  source: z.string(),
  target: z.string(),
  sourceHandle: z.string().nullish(),
  targetHandle: z.string().nullish(),
  type: z.string().optional(),
  label: z.string().optional(),
  animated: z.boolean().optional(),
  markerStart: markerSchema.optional(),
  markerEnd: markerSchema.optional(),
  style: z.object({
    stroke: z.string().optional(),
    strokeWidth: z.number().optional(),
    strokeDasharray: z.string().optional(),
  }).optional(),
});

const snapshotSchema = z.object({ nodes: z.array(nodeSchema), edges: z.array(edgeSchema) })
  .refine(({ nodes, edges }) => {
    const nodeIds = new Set(nodes.map(({ id }) => id));
    return nodeIds.size === nodes.length &&
      new Set(edges.map(({ id }) => id)).size === edges.length &&
      edges.every(({ source, target }) => nodeIds.has(source) && nodeIds.has(target));
  });

export function parseMindmapSnapshot(raw: string | null): MindmapSnapshot | null {
  if (raw === null) return null;
  try {
    const result = snapshotSchema.safeParse(JSON.parse(raw));
    return result.success ? result.data : null;
  } catch (error) {
    if (error instanceof SyntaxError) return null;
    throw error;
  }
}

export function serializeMindmapSnapshot(snapshot: MindmapSnapshot): string {
  return JSON.stringify(snapshotSchema.parse(snapshot));
}
