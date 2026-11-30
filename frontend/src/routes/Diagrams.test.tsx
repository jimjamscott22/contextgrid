import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/endpoints";
import Diagrams from "./Diagrams";

vi.mock("@/lib/api/endpoints", () => ({
  api: { graph: vi.fn(), overviewMermaid: vi.fn() },
}));
vi.mock("@/components/ThemeProvider", () => ({
  useTheme: () => ({ themeMode: "light" }),
}));
vi.mock("@/components/Mermaid", () => ({
  Mermaid: ({ chart }: { chart: string }) => <div>{chart}</div>,
}));
vi.mock("reactflow", async (importOriginal) => ({
  ...await importOriginal<typeof import("reactflow")>(),
  default: ({ children }: { children: ReactNode }) => children,
  Background: () => null,
  Controls: () => null,
  MiniMap: () => null,
  Panel: ({ children }: { children: ReactNode }) => children,
}));

const graph = vi.mocked(api.graph);
const mermaid = vi.mocked(api.overviewMermaid);
const chart = { diagram_type: "flowchart", diagram: "flowchart LR; A --> B" };
const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });

function open() {
  return render(<QueryClientProvider client={client}><Diagrams /></QueryClientProvider>);
}
function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

beforeEach(() => {
  graph.mockReset().mockResolvedValue({ nodes: [], edges: [] });
  mermaid.mockReset().mockResolvedValue(chart);
});
afterEach(() => {
  cleanup();
  client.clear();
  localStorage.clear();
});

it("renders studio while mermaid fails", async () => {
  mermaid.mockRejectedValue(new Error("Mermaid unavailable"));
  open();
  expect(await screen.findByRole("button", { name: "Add Node" })).toBeTruthy();
  expect(mermaid).not.toHaveBeenCalled();
  click("Static Mermaid");
  expect(await screen.findByText("Mermaid unavailable")).toBeTruthy();
  click("Interactive Studio");
  expect(screen.getByText(/starter mindmap/i)).toBeTruthy();
  expect(screen.queryByText("Mermaid unavailable")).toBeNull();
});

it("renders mermaid while graph fails", async () => {
  graph.mockRejectedValue(new Error("Graph unavailable"));
  open();
  expect(await screen.findByText("Graph unavailable")).toBeTruthy();
  expect(screen.queryByText(/starter mindmap/i)).toBeNull();
  click("Static Mermaid");
  expect(await screen.findByText("Workspace overview (flowchart)")).toBeTruthy();
});

it.each(["graph", "mermaid"] as const)("healthy tab works while other request never resolves (%s)", async (endpoint) => {
  if (endpoint === "graph") graph.mockImplementation(() => new Promise(() => {}));
  else mermaid.mockImplementation(() => new Promise(() => {}));
  open();
  click("Static Mermaid");
  if (endpoint === "graph") {
    expect(await screen.findByText("Workspace overview (flowchart)")).toBeTruthy();
  } else {
    expect(await screen.findByText(/Loading Mermaid/)).toBeTruthy();
    click("Interactive Studio");
    expect(await screen.findByRole("button", { name: "Add Node" })).toBeTruthy();
  }
});

it("retries only the failed view", async () => {
  mermaid.mockRejectedValueOnce(new Error("Mermaid unavailable"));
  open();
  await screen.findByRole("button", { name: "Add Node" });
  click("Static Mermaid");
  await screen.findByText("Mermaid unavailable");
  click("Retry");
  expect(await screen.findByText("Workspace overview (flowchart)")).toBeTruthy();
  expect(mermaid).toHaveBeenCalledTimes(2);
  expect(graph).toHaveBeenCalledTimes(1);
});

it("retains unsaved studio edits across tab switches", async () => {
  open();
  fireEvent.click(await screen.findByRole("button", { name: "Add Node" }));
  fireEvent.change(screen.getByLabelText("Label Text"), { target: { value: "Unsaved edit" } });
  click("Static Mermaid");
  await screen.findByText("Workspace overview (flowchart)");
  click("Interactive Studio");
  expect(screen.getByDisplayValue("Unsaved edit")).toBeTruthy();
});

it.each([" ", "mindmap\n  root((ContextGrid))"])("explains an empty Mermaid result (%s)", async (diagram) => {
  mermaid.mockResolvedValue({ diagram_type: "mindmap", diagram });
  open();
  click("Static Mermaid");
  expect(await screen.findByText("No Mermaid diagram yet")).toBeTruthy();
});
