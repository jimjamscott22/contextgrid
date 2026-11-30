import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { GraphData } from "@/lib/api/types";
import { GraphProjectList } from "./GraphProjectList";

afterEach(cleanup);

it("searches case-insensitively, filters by status, and shows the entire selected label", () => {
  const longLabel = "Alpha project with a very long name ".repeat(4).trim();
  const data: GraphData = {
    nodes: [
      { id: 1, label: longLabel, status: "active", project_type: null, primary_language: null },
      { id: 2, label: "Beta project", status: "idea", project_type: null, primary_language: null },
    ],
    edges: [],
  };
  const select = vi.fn();
  render(<GraphProjectList data={data} onSelect={select} />);
  fireEvent.change(screen.getByLabelText("Search projects"), { target: { value: "aLpHa" } });
  expect(screen.queryByRole("button", { name: /Beta/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Alpha/ }));
  expect(select).toHaveBeenCalledWith("1");
  expect(screen.getByRole("region", { name: "Selected node details" }).textContent).toContain(longLabel);
  fireEvent.change(screen.getByLabelText("Project status"), { target: { value: "idea" } });
  expect(screen.getByText("No matching nodes.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(screen.getByRole("button", { name: /Beta/ })).toBeTruthy();
});
