import { afterEach, expect, it, vi } from "vitest";

import { request, UNAUTHORIZED_EVENT } from "./client";

function stubResponse(status: number) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: status < 400,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => ({ detail: "x" }),
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("never sends a build-time token", async () => {
  vi.stubEnv("VITE_API_TOKEN", "frontend-test-token");
  const fetchMock = stubResponse(200);

  await request("/api/health");

  expect(JSON.stringify(fetchMock.mock.calls)).not.toContain("frontend-test-token");
});

it.each([[401, 1], [403, 0], [500, 0]])("on %i announces sign-out %i times", async (status, times) => {
  stubResponse(status);
  const listener = vi.fn();
  window.addEventListener(UNAUTHORIZED_EVENT, listener);

  await expect(request("/api/health")).rejects.toThrow();

  window.removeEventListener(UNAUTHORIZED_EVENT, listener);
  expect(listener).toHaveBeenCalledTimes(times);
});
