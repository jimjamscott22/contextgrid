import { StrictMode, type ComponentProps } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import ReactFlow, { MarkerType } from "reactflow";
import type { GraphData } from "@/lib/api/types";
import { InteractiveMindmap } from "./InteractiveMindmap";

const theme = vi.hoisted(() => ({ mode: "light" }));

vi.mock("@/components/ThemeProvider", () => ({
  useTheme: () => ({ themeMode: theme.mode }),
}));

vi.mock("reactflow", async (importOriginal) => {
  const flow = await importOriginal<typeof import("reactflow")>();
  const Nothing = () => null;
  return {
    ...flow,
    default: ({ nodes, edges, children, onNodeClick, onPaneClick, onConnect }: ComponentProps<typeof ReactFlow>) => (
      <>
        {nodes?.map((node) => (
          <button key={node.id} onClick={(event) => onNodeClick?.(event, node)}>
            {node.data.label}
          </button>
        ))}
        <button onClick={onPaneClick}>Canvas pane</button>
        <button onClick={() => onConnect?.({ source: "1", target: "2", sourceHandle: "right", targetHandle: "left" })}>
          Connect custom edge
        </button>
        <span data-testid="flow-edges" hidden>{JSON.stringify(edges)}</span>
        {children}
      </>
    ),
    Background: Nothing,
    Controls: Nothing,
    MiniMap: Nothing,
    Panel: ({ children }: ComponentProps<typeof flow.Panel>) => children,
  };
});

const storageKey = "contextgrid_mindmap_layout_v1";
const graph: GraphData = {
  nodes: [
    { id: 1, label: "First", status: "active", project_type: null, primary_language: null },
    { id: 2, label: "Second", status: "idea", project_type: null, primary_language: null },
  ],
  edges: [],
};

function studio(data?: GraphData) {
  return <StrictMode><InteractiveMindmap initialData={data} /></StrictMode>;
}

function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

function canvas() {
  return within(screen.getByRole("region", { name: "Mindmap canvas" }));
}

function editLabel(value: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value } });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  theme.mode = "light";
});

it("keeps edits after deselection", () => {
  render(studio(graph));
  fireEvent.click(canvas().getByRole("button", { name: "First" }));
  editLabel("Edited");
  click("Canvas pane");
  fireEvent.click(canvas().getByRole("button", { name: "Edited" }));
  expect(screen.getByDisplayValue("Edited")).toBeTruthy();
});

it("keeps newly added node", () => {
  render(studio(graph));
  click("Add Node");
  click("Canvas pane");
  expect(canvas().getByRole("button", { name: "New Node" })).toBeTruthy();
});

it("keeps edits after equivalent data refresh and theme change", () => {
  const view = render(studio());
  view.rerender(studio(graph));
  fireEvent.click(canvas().getByRole("button", { name: "First" }));
  editLabel("Edited");
  theme.mode = "dark";
  view.rerender(studio(structuredClone(graph)));
  expect(screen.getByDisplayValue("Edited")).toBeTruthy();
});

it("does not restore a deleted node", () => {
  render(studio(graph));
  fireEvent.click(canvas().getByRole("button", { name: "Second" }));
  click("Delete Node");
  expect(screen.queryByRole("button", { name: "Second" })).toBeNull();
});

it("restores an intentionally empty snapshot until Reset", () => {
  localStorage.setItem(storageKey, '{"nodes":[],"edges":[]}');
  const view = render(studio(graph));
  expect(screen.queryByRole("button", { name: "First" })).toBeNull();
  const updated = structuredClone(graph);
  updated.nodes[0].label = "Latest";
  view.rerender(studio(updated));
  click("Reset Layout");
  expect(canvas().getByRole("button", { name: "Latest" })).toBeTruthy();
});

it("recovers if storage access fails and never reports a failed save as success", () => {
  const denied = () => { throw new DOMException("Blocked", "SecurityError"); };
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(denied);
  const write = vi.spyOn(Storage.prototype, "setItem");
  render(studio(graph));
  expect(screen.getByRole("alert").textContent).toContain("read");
  click("Save Layout");
  expect(screen.getByRole("status").textContent).toContain("Saved");
  write.mockImplementation(denied);
  click("Save Layout");
  expect(screen.getByRole("alert").textContent).toContain("save");
  expect(screen.queryByText("Saved!")).toBeNull();
});


it("renders directed relationship labels and distinct inferred strokes", () => {
  render(studio({
    nodes: graph.nodes,
    edges: [
      { source: 1, target: 2, relationship_type: "depends_on", is_inferred: false },
      { source: 2, target: 1, relationship_type: "part_of", is_inferred: false },
      { source: 1, target: 2, relationship_type: "related_to", is_inferred: true },
    ],
  }));
  const edges = JSON.parse(screen.getByTestId("flow-edges").textContent || "[]");
  expect(edges.map(({ label, source, target }: { label: string; source: string; target: string }) => [label, source, target])).toEqual([
    ["Depends on", "1", "2"], ["Part of", "2", "1"], ["Related to", "1", "2"],
  ]);
  expect(edges[0].markerEnd.type).toBe(MarkerType.ArrowClosed);
  expect(edges[0].style.strokeDasharray).toBeUndefined();
  expect(edges[2].style.strokeDasharray).toBeTruthy();
  expect(screen.getByText("Inferred relationship")).toBeTruthy();
});

it("restores custom connections without assigning a relationship label", () => {
  const view = render(studio(graph));
  click("Connect custom edge");
  click("Save Layout");
  view.unmount();
  render(studio(graph));
  expect(JSON.parse(screen.getByTestId("flow-edges").textContent || "[]")).toMatchObject([
    { source: "1", target: "2", sourceHandle: "right", targetHandle: "left" },
  ]);
  expect(screen.getByTestId("flow-edges").textContent).not.toContain('"label"');
});

it("filters without deleting saved or edited nodes and includes custom nodes in All", () => {
  render(studio(graph));
  click("Add Node");
  editLabel("Custom plan");
  fireEvent.change(screen.getByLabelText("Project status"), { target: { value: "active" } });
  expect(canvas().queryByRole("button", { name: "Custom plan" })).toBeNull();
  expect(canvas().getByRole("button", { name: "First" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Search projects"), { target: { value: "missing" } });
  expect(screen.getByText("No matching nodes.")).toBeTruthy();
  click("Clear filters");
  expect(canvas().getByRole("button", { name: "Custom plan" })).toBeTruthy();
});
