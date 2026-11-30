import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

// Mock mermaid before importing the component
vi.mock("mermaid", () => ({
  default: {
    initialize: vi.fn(),
    render: vi.fn(),
  },
}));

const theme = vi.hoisted(() => ({ mode: "light" }));

vi.mock("@/components/ThemeProvider", () => ({
  useTheme: () => ({ themeMode: theme.mode }),
}));

import mermaid from "mermaid";
import { Mermaid } from "@/components/Mermaid";

const mockMermaid = mermaid as unknown as {
  initialize: ReturnType<typeof vi.fn>;
  render: ReturnType<typeof vi.fn>;
};

const graphSvg = '<svg viewBox="0 0 800 400" style="max-width: 800px;"><text>diagram</text></svg>';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  theme.mode = "light";
});

describe("Mermaid component error rendering", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockMermaid.initialize.mockImplementation(() => {});
  });

  it("renders error as escaped text — XSS payload is not injected as markup", async () => {
    const xssPayload = '<img src=x onerror="alert(1)">';
    mockMermaid.render.mockRejectedValue(new Error(xssPayload));

    const { container } = render(<Mermaid chart="invalid" id="test-mermaid" />);

    await waitFor(() => {
      const pre = container.querySelector("pre");
      expect(pre).not.toBeNull();
      // Text content is the raw error string (correct)
      expect(pre!.textContent).toContain("img src=x");
      // If XSS worked, innerHTML would contain a literal <img ...> tag
      // React escapes it to &lt;img ..., so the img element is never created
      expect(pre!.innerHTML).not.toContain("<img");
    });

    // If the payload were injected as HTML, an img element would exist in the document
    expect(document.querySelector("img")).toBeNull();
  });

  it("renders mermaid SVG on success without error element", async () => {
    mockMermaid.render.mockResolvedValue({ svg: graphSvg });

    const { container } = render(<Mermaid chart="graph TD; A-->B" id="test-mermaid-2" />);

    await waitFor(() => {
      const div = screen.getByRole("region", { name: "Mermaid diagram viewport" });
      expect(div?.innerHTML).toContain("diagram");
      // No error pre element on success
      expect(container.querySelector("pre")).toBeNull();
    });
  });
});

function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

function deferredRender() {
  let resolve!: (value: { svg: string }) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<{ svg: string }>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

it("zooms, fits inside measured dimensions, and restores actual size", async () => {
  mockMermaid.render.mockResolvedValue({ svg: graphSvg });
  render(<Mermaid chart="graph LR; A-->B" />);
  const viewport = screen.getByRole("region", { name: "Mermaid diagram viewport" });
  const width = vi.spyOn(viewport, "clientWidth", "get").mockReturnValue(160);
  vi.spyOn(viewport, "clientHeight", "get").mockReturnValue(200);
  let resize!: () => void;
  vi.stubGlobal("ResizeObserver", class {
    constructor(onResize: () => void) { resize = onResize; }
    observe() {}
    disconnect() {}
  });
  await waitFor(() => expect(viewport.querySelector("svg")).toBeTruthy());
  const graphic = viewport.querySelector<HTMLElement>(".mermaid-graphic")!;
  expect(graphic.style.width).toBe("800px");
  click("Zoom out");
  expect(graphic.style.width).toBe("600px");
  click("Fit diagram");
  expect(screen.getByLabelText("Mermaid zoom").textContent).toBe("20%");
  expect(graphic.style.width).toBe("160px");
  expect(screen.getByText(/small labels/)).toBeTruthy();
  width.mockReturnValue(400);
  act(() => resize());
  expect(graphic.style.width).toBe("400px");
  click("Actual size");
  expect(screen.getByLabelText("Mermaid zoom").textContent).toBe("100%");
  expect(graphic.style.width).toBe("800px");
  expect(graphic.style.height).toBe("400px");
  expect(viewport.tabIndex).toBe(0);
});

it("uses intrinsic pixel dimensions and disables manual controls at each zoom limit", async () => {
  mockMermaid.render.mockResolvedValue({ svg: '<svg width="480px" height="320"></svg>' });
  render(<Mermaid chart="graph LR; A-->B" />);
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "Zoom out" }).disabled).toBe(false));
  for (let i = 0; i < 3; i++) click("Zoom out");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Zoom out" }).disabled).toBe(true);
  expect(screen.getByLabelText("Mermaid zoom").textContent).toBe("25%");
  expect(document.querySelector<HTMLElement>(".mermaid-graphic")?.style.height).toBe("80px");
  for (let i = 0; i < 7; i++) click("Zoom in");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Zoom in" }).disabled).toBe(true);
  expect(screen.getByLabelText("Mermaid zoom").textContent).toBe("200%");
});

it.each(["resolve", "reject"] as const)("ignores an obsolete render that later %ss", async (outcome) => {
  const first = deferredRender();
  const second = deferredRender();
  mockMermaid.render.mockImplementation((_, chart) => chart === "A" ? first.promise : second.promise);
  const view = render(<Mermaid chart="A" />);
  view.rerender(<Mermaid chart="B" />);
  await act(async () => second.resolve({ svg: '<svg viewBox="0 0 100 100"><text>Current</text></svg>' }));
  await act(async () => {
    if (outcome === "resolve") first.resolve({ svg: "<svg><text>Stale</text></svg>" });
    else first.reject(new Error("Stale error"));
  });
  expect(screen.getByText("Current")).toBeTruthy();
  expect(screen.queryByText(/Stale/)).toBeNull();
});

it("clears old SVG on a theme rerender failure and keeps errors escaped", async () => {
  const next = deferredRender();
  mockMermaid.render.mockResolvedValueOnce({ svg: graphSvg }).mockReturnValueOnce(next.promise);
  const view = render(<Mermaid chart="graph LR; A-->B" />);
  await screen.findByText("diagram");
  theme.mode = "dark";
  view.rerender(<Mermaid chart="graph LR; A-->B" />);
  expect(screen.queryByText("diagram")).toBeNull();
  expect(mockMermaid.initialize).toHaveBeenLastCalledWith(expect.objectContaining({ theme: "dark", securityLevel: "strict" }));
  await act(async () => next.reject(new Error("<img src=x>")));
  expect(screen.getByRole("alert").textContent).toContain("<img src=x>");
  expect(document.querySelector("img")).toBeNull();
});

it("ignores a render that resolves after unmount", async () => {
  const pending = deferredRender();
  mockMermaid.render.mockReturnValueOnce(pending.promise);
  const view = render(<Mermaid chart="A" />);
  view.unmount();
  await act(async () => pending.resolve({ svg: graphSvg }));
  expect(document.querySelector("svg")).toBeNull();
});
