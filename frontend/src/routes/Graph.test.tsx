import type { ComponentProps } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import ReactFlow from "reactflow";
import { api } from "@/lib/api/endpoints";
import Graph from "./Graph";

vi.mock("@/lib/api/endpoints", () => ({ api: { graph: vi.fn() } }));
vi.mock("@/components/ThemeProvider", () => ({ useTheme: () => ({ themeMode: "light" }) }));
vi.mock("reactflow", async (original) => ({
  ...await original<typeof import("reactflow")>(),
  default: ({ nodes, onNodeClick, children }: ComponentProps<typeof ReactFlow>) => (
    <div aria-label="Canvas test" role="region">
      {nodes?.map((node) => <button key={node.id} onClick={(e) => onNodeClick?.(e, node)}>{node.data.label}</button>)}
      {children}
    </div>
  ),
  Background: () => null,
  Controls: () => null,
  MiniMap: () => null,
}));

function Location() {
  return <span>{useLocation().pathname}</span>;
}

afterEach(cleanup);

it("filters the canvas, keeps readable details, and navigates to the original project route", async () => {
  vi.mocked(api.graph).mockResolvedValue({
    nodes: [
      { id: 1, label: "Alpha", status: "active", project_type: null, primary_language: null },
      { id: 2, label: "Beta", status: "idea", project_type: null, primary_language: null },
    ],
    edges: [],
  });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter><Graph /><Location /></MemoryRouter></QueryClientProvider>);
  const canvas = within(await screen.findByRole("region", { name: "Canvas test" }));
  const list = within(screen.getByRole("region", { name: "Project list" }));
  fireEvent.change(list.getByLabelText("Search projects"), { target: { value: "bETA" } });
  expect(canvas.queryByRole("button", { name: "Alpha" })).toBeNull();
  fireEvent.click(list.getByRole("button", { name: /Beta/ }));
  expect(screen.getByRole("region", { name: "Selected node details" }).textContent).toContain("Beta");
  expect(screen.getByRole("link", { name: "Open project" }).getAttribute("href")).toBe("/projects/2");
  fireEvent.change(list.getByLabelText("Project status"), { target: { value: "active" } });
  expect(canvas.queryByRole("button", { name: "Beta" })).toBeNull();
  fireEvent.click(list.getByRole("button", { name: "Clear filters" }));
  fireEvent.click(canvas.getByRole("button", { name: "Alpha" }));
  expect(screen.getByText("/projects/1")).toBeTruthy();
});
