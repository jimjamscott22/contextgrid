import { StrictMode, type ComponentProps } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import ReactFlow from "reactflow";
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
    default: ({ nodes, children, onNodeClick, onPaneClick }: ComponentProps<typeof ReactFlow>) => (
      <>
        {nodes?.map((node) => (
          <button key={node.id} onClick={(event) => onNodeClick?.(event, node)}>
            {node.data.label}
          </button>
        ))}
        <button onClick={onPaneClick}>Canvas pane</button>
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
  click("First");
  editLabel("Edited");
  click("Canvas pane");
  click("Edited");
  expect(screen.getByDisplayValue("Edited")).toBeTruthy();
});

it("keeps newly added node", () => {
  render(studio(graph));
  click("Add Node");
  click("Canvas pane");
  expect(screen.getByRole("button", { name: "New Node" })).toBeTruthy();
});

it("keeps edits after equivalent data refresh and theme change", () => {
  const view = render(studio());
  view.rerender(studio(graph));
  click("First");
  editLabel("Edited");
  theme.mode = "dark";
  view.rerender(studio(structuredClone(graph)));
  expect(screen.getByDisplayValue("Edited")).toBeTruthy();
});

it("does not restore a deleted node", () => {
  render(studio(graph));
  click("Second");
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
  expect(screen.getByRole("button", { name: "Latest" })).toBeTruthy();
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
