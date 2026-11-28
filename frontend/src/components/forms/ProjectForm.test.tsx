import type { ComponentProps } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProjectForm } from "@/components/forms/ProjectForm";
import { ToastProvider } from "@/components/Toast";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type { GitHubRepoPreview } from "@/lib/api/types";

vi.mock("@/hooks/useSidebarProjects", () => ({
  useSidebarProjects: () => ({ data: { projects: [{ project_group: "Work" }, { project_group: "Learning" }] } }),
}));

function renderForm(props: Partial<ComponentProps<typeof ProjectForm>> = {}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <ProjectForm onSubmit={vi.fn()} {...props} />
      </ToastProvider>
    </QueryClientProvider>
  );
}

const EXPECTED_OPTIONS = [
  ["", "—"],
  ["web-app", "Web App"],
  ["cli", "CLI"],
  ["documentation", "Documentation"],
  ["college", "College"],
  ["desktop-app", "Desktop"],
  ["pwa", "PWA"],
  ["llm-integrated", "LLM-based/integrated"],
  ["website", "Website"],
];

describe("ProjectForm project type selector", () => {
  it("renders the canonical project types in the approved order", () => {
    renderForm();

    const select = screen.getByLabelText("Type") as HTMLSelectElement;
    const options = Array.from(select.options).map((option) => [
      option.value,
      option.textContent,
    ]);

    expect(options).toEqual(EXPECTED_OPTIONS);
    expect(options.map(([value]) => value)).not.toContain("other");
  });

  it("submits the canonical value selected by the user", async () => {
    const onSubmit = vi.fn();
    renderForm({ onSubmit });

    fireEvent.change(screen.getByLabelText("Name"), {
      target: { value: "Portfolio" },
    });
    fireEvent.change(screen.getByLabelText("Type"), {
      target: { value: "desktop-app" },
    });
    fireEvent.change(screen.getByLabelText("Package manager"), {
      target: { value: "pnpm" },
    });
    fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form")!);

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Portfolio",
          project_type: "desktop-app",
          package_manager: "pnpm",
        })
      );
    });
  });

  it("submits null package_manager when cleared in the edit dialog", async () => {
    const onSubmit = vi.fn();
    renderForm({
      defaultValues: {
        name: "Portfolio",
        status: "active",
        package_manager: "pnpm",
        progress: 50,
      },
      onSubmit,
    });

    const pmInput = screen.getByLabelText("Package manager") as HTMLInputElement;
    expect(pmInput.value).toBe("pnpm");

    fireEvent.change(pmInput, {
      target: { value: "   " },
    });
    fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form")!);

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Portfolio",
          package_manager: null,
        })
      );
    });
  });

  it("suggests existing groups and submits a trimmed custom group", async () => {
    const onSubmit = vi.fn();
    renderForm({ defaultValues: { name: "Demo" }, onSubmit });
    const input = screen.getByLabelText("Group") as HTMLInputElement;
    expect(document.querySelector('datalist option[value="Work"]')).not.toBeNull();
    fireEvent.change(input, { target: { value: " Personal " } });
    fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form")!);
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ project_group: "Personal" })));
  });

  it("clears an existing group with a blank value", async () => {
    const onSubmit = vi.fn();
    renderForm({ defaultValues: { name: "Demo", project_group: "Work" }, onSubmit });
    fireEvent.change(screen.getByLabelText("Group"), { target: { value: "   " } });
    fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form")!);
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ project_group: null })));
  });
});

const PREVIEW: GitHubRepoPreview = {
  owner: "jimjamscott22",
  repo: "contextgrid",
  repo_url: "https://github.com/jimjamscott22/contextgrid",
  name: "contextgrid",
  description: "Local-first project tracker",
  primary_language: "Python",
  stack: "FastAPI + React + Tailwind",
  stack_source: "manifests",
  package_manager: "uv + npm",
};

function value(label: string): string {
  return (screen.getByLabelText(label) as HTMLInputElement | HTMLTextAreaElement).value;
}

describe("ProjectForm GitHub fetch", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("disables Fetch while the repo URL is empty", () => {
    renderForm();
    const button = screen.getByRole("button", { name: "Fetch details from GitHub" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Repo URL"), { target: { value: "   " } });
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Repo URL"), {
      target: { value: "https://github.com/jimjamscott22/contextgrid" },
    });
    expect(button.disabled).toBe(false);
  });

  it("fills only empty fields and keeps a typed name", async () => {
    const spy = vi.spyOn(api, "githubPreview").mockResolvedValue(PREVIEW);
    renderForm();

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "My Tracker" } });
    fireEvent.change(screen.getByLabelText("Repo URL"), {
      target: { value: "https://github.com/jimjamscott22/contextgrid" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fetch details from GitHub" }));

    await waitFor(() => expect(value("Stack")).toBe("FastAPI + React + Tailwind"));
    expect(spy).toHaveBeenCalledWith("https://github.com/jimjamscott22/contextgrid");
    expect(value("Name")).toBe("My Tracker");
    expect(value("Description")).toBe("Local-first project tracker");
    expect(value("Primary language")).toBe("Python");
    expect(value("Package manager")).toBe("uv + npm");
    expect(await screen.findByText("Filled 4 fields from GitHub")).toBeTruthy();
  });

  it("rewrites an SSH repo URL to the canonical https URL and submits it", async () => {
    vi.spyOn(api, "githubPreview").mockResolvedValue(PREVIEW);
    const onSubmit = vi.fn();
    renderForm({ onSubmit });

    fireEvent.change(screen.getByLabelText("Repo URL"), {
      target: { value: "git@github.com:jimjamscott22/contextgrid.git" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fetch details from GitHub" }));

    await waitFor(() => expect(value("Repo URL")).toBe("https://github.com/jimjamscott22/contextgrid"));
    fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form")!);
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "contextgrid",
          repo_url: "https://github.com/jimjamscott22/contextgrid",
        })
      )
    );
  });

  it("ignores a preview if the repo URL changed while fetching", async () => {
    let resolve: (p: GitHubRepoPreview) => void = () => {};
    vi.spyOn(api, "githubPreview").mockReturnValue(
      new Promise<GitHubRepoPreview>((r) => {
        resolve = r;
      }),
    );
    renderForm();

    fireEvent.change(screen.getByLabelText("Repo URL"), {
      target: { value: "https://github.com/jimjamscott22/contextgrid" },
    });
    const button = screen.getByRole("button", { name: "Fetch details from GitHub" }) as HTMLButtonElement;
    fireEvent.click(button);
    fireEvent.change(screen.getByLabelText("Repo URL"), {
      target: { value: "git@github.com:other/repo.git" },
    });
    resolve(PREVIEW);

    await waitFor(() => expect(button.textContent).toBe("Fetch"));
    expect(value("Repo URL")).toBe("git@github.com:other/repo.git");
    expect(value("Name")).toBe("");
    expect(value("Stack")).toBe("");
    expect(await screen.findByText("Repo URL changed during fetch — click Fetch again")).toBeTruthy();
  });

  it("reports when there is nothing to fill", async () => {
    vi.spyOn(api, "githubPreview").mockResolvedValue({
      ...PREVIEW, name: null, description: null, primary_language: null, stack: null, package_manager: null,
    });
    renderForm({ defaultValues: { repo_url: "https://github.com/a/b" } });
    fireEvent.click(screen.getByRole("button", { name: "Fetch details from GitHub" }));
    expect(await screen.findByText("Nothing to fill — fields already set")).toBeTruthy();
  });

  it("shows the API error and leaves fields unchanged", async () => {
    vi.spyOn(api, "githubPreview").mockRejectedValue(
      new ApiError(404, "Repository a/b was not found on GitHub. If it is private, set GITHUB_TOKEN in .env."),
    );
    renderForm({ defaultValues: { name: "Keep me", repo_url: "https://github.com/a/b" } });
    fireEvent.click(screen.getByRole("button", { name: "Fetch details from GitHub" }));

    expect(await screen.findByText("Repository a/b was not found on GitHub. If it is private, set GITHUB_TOKEN in .env.")).toBeTruthy();
    expect(value("Name")).toBe("Keep me");
    expect(value("Stack")).toBe("");
    expect(value("Repo URL")).toBe("https://github.com/a/b");
  });
});
