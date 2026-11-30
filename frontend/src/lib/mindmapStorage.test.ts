import { expect, it } from "vitest";
import { MarkerType } from "reactflow";
import { parseMindmapSnapshot, serializeMindmapSnapshot, type MindmapSnapshot } from "./mindmapStorage";

const snapshot: MindmapSnapshot = {
  nodes: [
    { id: "1", type: "editableNode", position: { x: -12, y: 40 }, data: { label: "First", bgColor: "#ffffff" } },
    { id: "custom", type: "editableNode", position: { x: 20, y: 50 }, data: { label: "" } },
  ],
  edges: [{ id: "edge", source: "1", target: "custom", sourceHandle: "right", markerEnd: { type: MarkerType.ArrowClosed } }],
};

it("restores legacy positions, colors, and connections", () => {
  expect(parseMindmapSnapshot(JSON.stringify(snapshot))).toEqual(snapshot);
});

it("keeps an intentionally empty snapshot", () => {
  expect(parseMindmapSnapshot('{"nodes":[],"edges":[]}')).toEqual({ nodes: [], edges: [] });
});

it.each([null, "{", '{"nodes":[]}', '{"nodes":[{"position":{"x":1e400,"y":0}}],"edges":[]}'])(
  "rejects a missing or invalid snapshot (%s)",
  (raw) => expect(parseMindmapSnapshot(raw)).toBeNull(),
);

it("strips transient node state and callbacks when saving", () => {
  const edited = structuredClone(snapshot);
  edited.nodes[0].selected = true;
  edited.nodes[0].data.onDeleteNode = () => {};
  expect(parseMindmapSnapshot(serializeMindmapSnapshot(edited))).toEqual(snapshot);
});
