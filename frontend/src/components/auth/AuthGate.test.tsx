import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/Toast";
import { UNAUTHORIZED_EVENT } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { AuthGate } from "./AuthGate";
import { SignOutButton } from "./SignOutButton";

vi.mock("@/lib/api/endpoints", () => ({
  api: { session: vi.fn(), login: vi.fn(), logout: vi.fn() },
}));

const OPEN = { auth_required: false, authenticated: true };
const SIGNED_IN = { auth_required: true, authenticated: true };
const SIGNED_OUT = { auth_required: true, authenticated: false };

function mount() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthGate>
          <p>App content</p>
          <SignOutButton />
        </AuthGate>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return queryClient;
}

beforeEach(() => void vi.resetAllMocks());
afterEach(cleanup);

it("shows the app with no sign-out button when the server has no token", async () => {
  vi.mocked(api.session).mockResolvedValue(OPEN);
  const queryClient = mount();
  await waitFor(() => expect(queryClient.getQueryData(["session"])).toEqual(OPEN));
  expect(screen.getByText("App content")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
});

it("rejects a wrong token, then signs in with the right one", async () => {
  vi.mocked(api.session).mockResolvedValue(SIGNED_OUT);
  vi.mocked(api.login)
    .mockRejectedValueOnce(new Error("That token is not correct."))
    .mockResolvedValueOnce(SIGNED_IN);
  mount();

  const input = await screen.findByLabelText("API token");
  expect(screen.queryByText("App content")).toBeNull();
  fireEvent.change(input, { target: { value: "secret" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect((await screen.findByRole("alert")).textContent).toBe("That token is not correct.");

  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByText("App content")).toBeTruthy();
  expect(api.login).toHaveBeenLastCalledWith("secret");
});

it("asks for sign-in again when the session expires", async () => {
  vi.mocked(api.session).mockResolvedValue(SIGNED_IN);
  mount();
  await screen.findByRole("button", { name: "Sign out" });
  act(() => void window.dispatchEvent(new Event(UNAUTHORIZED_EVENT)));
  expect(await screen.findByLabelText("API token")).toBeTruthy();
});

it("signs out and forgets cached data", async () => {
  vi.mocked(api.session).mockResolvedValue(SIGNED_IN);
  vi.mocked(api.logout).mockResolvedValue({ message: "Signed out" });
  const queryClient = mount();
  queryClient.setQueryData(["projects"], ["private"]);

  fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

  expect(await screen.findByLabelText("API token")).toBeTruthy();
  expect(queryClient.getQueryData(["projects"])).toBeUndefined();
});
