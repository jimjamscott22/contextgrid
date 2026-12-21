import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Navbar } from "./Navbar";
import { ThemeProvider } from "@/components/ThemeProvider";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { qk } from "@/lib/api/keys";
import type { GitHubRepositoryList } from "@/lib/api/types";

const LIST: GitHubRepositoryList = {
  repositories: [
    { id: 2, name: "Alpha", html_url: "https://github.com/example/Alpha", private: false },
    { id: 1, name: "beta", html_url: "https://github.com/example/beta", private: true },
  ],
};

const clients: QueryClient[] = [];

function Location() {
  const location = useLocation();
  return <span data-testid="location">{location.pathname}</span>;
}

function renderNavbar() {
  localStorage.setItem("cg-theme", "light");
  const client = new QueryClient();
  clients.push(client);
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={["/tasks"]}>
          <Navbar onToggleSidebar={() => {}} />
          <Location />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  );
  return client;
}

function open() {
  fireEvent.click(screen.getByRole("button", { name: "GitHub repositories" }));
}

async function close() {
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
}

function search(value: string) {
  fireEvent.change(screen.getByRole("searchbox", { name: "Search repositories" }), { target: { value } });
}

function refresh() {
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
}

afterEach(() => {
  cleanup();
  localStorage.removeItem("cg-theme");
  for (const client of clients.splice(0)) client.clear();
  vi.restoreAllMocks();
});

describe("GitHub repository browser", () => {
  it("fetches only on open, focuses search, filters locally, and restores focus on Close", async () => {
    const fetch = vi.spyOn(api, "githubRepositories").mockResolvedValue(LIST);
    renderNavbar();
    expect(fetch).not.toHaveBeenCalled();
    open();
    const dialog = screen.getByRole("dialog", { name: "GitHub repositories" });
    const link = await within(dialog).findByRole("link", { name: "beta (opens in a new tab)" });
    expect(within(dialog).getAllByRole("link").map((row) => row.textContent)).toEqual([
      "Alpha", "beta",
    ]);
    expect(link.getAttribute("href")).toBe("https://github.com/example/beta");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(within(dialog).getByText("Public")).toBeTruthy();
    expect(within(dialog).getByText("Private")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("searchbox"));
    search(" BET ");
    expect(within(dialog).getByText("1 of 2 repositories")).toBeTruthy();
    expect(within(dialog).getAllByRole("link")).toEqual([link]);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("location").textContent).toBe("/tasks");
    await close();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "GitHub repositories" })));
    open();
    expect((screen.getByRole("searchbox") as HTMLInputElement).value).toBe("");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("uses a five-minute freshness window and refreshes on expiry or demand", async () => {
    const fetch = vi.spyOn(api, "githubRepositories").mockResolvedValue(LIST);
    const now = Date.now();
    const clock = vi.spyOn(Date, "now").mockReturnValue(now);
    renderNavbar();
    open();
    await screen.findByText("2 of 2 repositories");
    await close();
    clock.mockReturnValue(now + 240_000);
    open();
    expect(screen.getByText("2 of 2 repositories")).toBeTruthy();
    expect(fetch).toHaveBeenCalledTimes(1);
    await close();
    clock.mockReturnValue(now + 300_001);
    open();
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    await waitFor(() => expect((screen.getByRole("button", { name: "Refresh" }) as HTMLButtonElement).disabled).toBe(false));
    search("bet");
    fetch.mockResolvedValue({ repositories: [...LIST.repositories, { id: 3, name: "betamax", html_url: "https://github.com/example/betamax", private: false }] });
    refresh();
    await screen.findByText("2 of 3 repositories");
    expect(fetch).toHaveBeenCalledTimes(3);
    expect((screen.getByRole("searchbox") as HTMLInputElement).value).toBe("bet");
  });

  it("shows loading, disables duplicate refreshes, and shows an empty result", async () => {
    let resolve!: (value: GitHubRepositoryList) => void;
    const fetch = vi.spyOn(api, "githubRepositories").mockReturnValue(new Promise((r) => { resolve = r; }));
    renderNavbar();
    open();
    expect(screen.getByText("Loading repositories…")).toBeTruthy();
    expect(screen.queryByText(/No owned repositories found/)).toBeNull();
    expect((screen.getByRole("button", { name: "Refresh" }) as HTMLButtonElement).disabled).toBe(true);
    refresh();
    expect(fetch).toHaveBeenCalledTimes(1);
    resolve({ repositories: [] });
    expect(await screen.findByText(/No owned repositories found/)).toBeTruthy();
    expect(screen.getByText("0 of 0 repositories")).toBeTruthy();
  });

  it("offers a clear-search action for no matches", async () => {
    vi.spyOn(api, "githubRepositories").mockResolvedValue(LIST);
    renderNavbar();
    open();
    await screen.findByText("2 of 2 repositories");
    search("unknown");
    expect(screen.getByText("No matches")).toBeTruthy();
    expect(screen.getByText("0 of 2 repositories")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(screen.getByText("2 of 2 repositories")).toBeTruthy();
  });

  it.each([401, 403, 503])("clears private cached data after access failure (%s) and can recover", async (status) => {
    const fetch = vi.spyOn(api, "githubRepositories").mockResolvedValue(LIST);
    const client = renderNavbar();
    open();
    await screen.findByText("2 of 2 repositories");
    fetch.mockRejectedValue(new ApiError(status, "Check token configuration"));
    refresh();
    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: /beta/ })).toBeNull();
    expect(client.getQueryData(qk.githubRepositories)).toBeNull();
    expect(screen.queryByText(/Showing stale results/)).toBeNull();
    await close();
    fetch.mockResolvedValue({ repositories: [] });
    open();
    await screen.findByText(/No owned repositories found/);
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it.each([new ApiError(502, "GitHub failed"), new ApiError(504, "GitHub timed out"), new ApiError(429, "Retry after 60 seconds"), new TypeError("offline")])(
    "preserves previous results on a transient failure and retries explicitly (%s)", async (error) => {
      const fetch = vi.spyOn(api, "githubRepositories").mockResolvedValue(LIST);
      const client = renderNavbar();
      open();
      await screen.findByText("2 of 2 repositories");
      search("bet");
      fetch.mockRejectedValue(error);
      refresh();
      await screen.findByText(/Showing stale results/);
      expect(screen.getByRole("link", { name: /beta/ })).toBeTruthy();
      expect(client.getQueryData(qk.githubRepositories)).toEqual(LIST);
      expect(fetch).toHaveBeenCalledTimes(2);
      fetch.mockResolvedValue(LIST);
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
      expect(fetch).toHaveBeenCalledTimes(3);
      expect(screen.getByText("1 of 2 repositories")).toBeTruthy();
    },
  );

  it("cancels an in-flight request on close", async () => {
    const fetch = vi.spyOn(api, "githubRepositories").mockImplementation(() => new Promise(() => {}));
    renderNavbar();
    open();
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    const signal = fetch.mock.calls[0][0];
    expect(signal?.aborted).toBe(false);
    await close();
    expect(signal?.aborted).toBe(true);
  });
});
