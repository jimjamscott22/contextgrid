import { afterEach, describe, expect, it, vi } from "vitest";

import { api, mapProjectQuery } from "./endpoints";

describe("mapProjectQuery", () => {
  it("forwards search to the API query string", () => {
    expect(mapProjectQuery({ search: "contextgrid" }).search).toBe("contextgrid");
  });

  it("omits empty search", () => {
    expect(mapProjectQuery({ search: "" }).search).toBeUndefined();
  });

  it.each([
    ["recent", "last_worked_at"],
    ["name", "name"],
    ["created", "created_at"],
    ["status", "status"],
  ] as const)("maps sort %s to sort_by %s", (sort, sortBy) => {
    expect(mapProjectQuery({ sort }).sort_by).toBe(sortBy);
  });

  it("forwards sort direction and omits it when unset", () => {
    expect(mapProjectQuery({ sort: "name", sort_order: "asc" }).sort_order).toBe("asc");
    expect(mapProjectQuery({ sort: "name" }).sort_order).toBeUndefined();
  });
});

describe("api.githubPreview", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("calls the preview endpoint with the encoded repo URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ owner: "o", repo: "r" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await api.githubPreview("git@github.com:o/r.git");

    expect(result).toEqual({ owner: "o", repo: "r" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/github/preview?url=git%40github.com%3Ao%2Fr.git");
    expect(init.method).toBe("GET");
  });
});

describe("api.githubRepositories", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("requests the complete list with the caller's cancellation signal", async () => {
    const signal = new AbortController().signal;
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"repositories":[]}', {
      status: 200,
      headers: { "content-type": "application/json" },
    }));
    vi.stubGlobal("fetch", fetchMock);

    expect(await api.githubRepositories(signal)).toEqual({ repositories: [] });
    expect(fetchMock).toHaveBeenCalledWith("/api/github/repositories", expect.objectContaining({
      method: "GET",
      signal,
      body: undefined,
    }));
  });
});
