import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DiagramFrame } from "./DiagramFrame";

afterEach(() => {
  cleanup();
  Reflect.deleteProperty(document, "fullscreenEnabled");
  Reflect.deleteProperty(document, "fullscreenElement");
  Reflect.deleteProperty(document, "exitFullscreen");
  Reflect.deleteProperty(HTMLElement.prototype, "requestFullscreen");
  vi.restoreAllMocks();
});

function enableFullscreen(request: () => Promise<void>) {
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: true });
  Object.defineProperty(HTMLElement.prototype, "requestFullscreen", { configurable: true, value: request });
}

it("hides Expand when native fullscreen is unavailable", () => {
  render(<DiagramFrame title="Viewer"><input aria-label="Edit" /></DiagramFrame>);
  expect(screen.queryByRole("button", { name: "Expand" })).toBeNull();
});

it("keeps the same children mounted on expand and exit and removes its listener", async () => {
  const remove = vi.spyOn(document, "removeEventListener");
  const setFullscreen = (value: Element | null) => {
    Object.defineProperty(document, "fullscreenElement", { configurable: true, value });
    document.dispatchEvent(new Event("fullscreenchange"));
  };
  const request = vi.fn(async function (this: HTMLElement) { setFullscreen(this); });
  const exit = vi.fn(async () => setFullscreen(null));
  enableFullscreen(request);
  Object.defineProperty(document, "exitFullscreen", { configurable: true, value: exit });
  const view = render(<DiagramFrame title="Viewer"><input aria-label="Edit" /></DiagramFrame>);
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "unsaved" } });
  fireEvent.click(screen.getByRole("button", { name: "Expand" }));
  fireEvent.click(await screen.findByRole("button", { name: "Exit fullscreen" }));
  expect(request).toHaveBeenCalledOnce();
  expect(exit).toHaveBeenCalledOnce();
  expect(screen.getByRole("textbox")).toBe(input);
  expect(screen.getByDisplayValue("unsaved")).toBe(input);
  view.unmount();
  expect(remove).toHaveBeenCalledWith("fullscreenchange", expect.any(Function));
});

it("shows a recoverable message when fullscreen is rejected", async () => {
  enableFullscreen(vi.fn().mockRejectedValue(new Error("Denied")));
  render(<DiagramFrame title="Viewer"><p>Diagram contents</p></DiagramFrame>);
  fireEvent.click(screen.getByRole("button", { name: "Expand" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("fullscreen"));
  expect(screen.getByText("Diagram contents")).toBeTruthy();
});
