import { describe, expect, it } from "vitest";

import type { GitHubRepoPreview } from "@/lib/api/types";
import { planPreviewFill } from "./githubPreview";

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

describe("planPreviewFill", () => {
  it("fills all five fields when the form is empty", () => {
    const current = {
      name: "",
      description: "",
      primary_language: "",
      stack: "",
      package_manager: "",
      repo_url: "https://github.com/jimjamscott22/contextgrid",
    };
    expect(planPreviewFill(current, PREVIEW)).toEqual([
      ["name", "contextgrid"],
      ["description", "Local-first project tracker"],
      ["primary_language", "Python"],
      ["stack", "FastAPI + React + Tailwind"],
      ["package_manager", "uv + npm"],
    ]);
  });

  it("treats null, undefined and whitespace as empty", () => {
    const current = { name: "  ", description: null, primary_language: undefined };
    const fields = planPreviewFill(current, PREVIEW).map(([f]) => f);
    expect(fields).toEqual(["name", "description", "primary_language", "stack", "package_manager"]);
  });

  it("keeps values the user typed", () => {
    const current = { name: "My Tracker", stack: "Python", description: "" };
    expect(planPreviewFill(current, PREVIEW)).toEqual([
      ["description", "Local-first project tracker"],
      ["primary_language", "Python"],
      ["package_manager", "uv + npm"],
    ]);
  });

  it("skips null or blank suggestions", () => {
    const sparse = { ...PREVIEW, description: null, stack: "  ", package_manager: null };
    expect(planPreviewFill({}, sparse).map(([f]) => f)).toEqual(["name", "primary_language"]);
  });

  it("rewrites a non-http repo URL to the canonical https URL", () => {
    const plan = planPreviewFill(
      { name: "x", description: "x", primary_language: "x", stack: "x", package_manager: "x",
        repo_url: "git@github.com:jimjamscott22/contextgrid.git" },
      PREVIEW,
    );
    expect(plan).toEqual([["repo_url", "https://github.com/jimjamscott22/contextgrid"]]);
  });

  it("leaves an http(s) repo URL the user typed untouched", () => {
    for (const repo_url of ["https://github.com/JimJamScott22/ContextGrid.git", "HTTP://github.com/a/b"]) {
      const plan = planPreviewFill({ repo_url }, PREVIEW);
      expect(plan.find(([f]) => f === "repo_url")).toBeUndefined();
    }
  });

  it("does not rewrite when there is no canonical URL", () => {
    const plan = planPreviewFill({ repo_url: "git@github.com:a/b.git" }, { ...PREVIEW, repo_url: null });
    expect(plan.find(([f]) => f === "repo_url")).toBeUndefined();
  });
});
