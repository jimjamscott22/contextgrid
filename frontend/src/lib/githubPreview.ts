import type { GitHubRepoPreview } from "@/lib/api/types";

/** Form fields the GitHub preview may fill. */
export type PreviewField =
  | "name"
  | "description"
  | "primary_language"
  | "stack"
  | "package_manager"
  | "repo_url";

type FieldValue = string | null | undefined;

export type PreviewFormState = Partial<Record<PreviewField, FieldValue>>;

const FILL_IF_EMPTY: Array<Exclude<PreviewField, "repo_url">> = [
  "name",
  "description",
  "primary_language",
  "stack",
  "package_manager",
];

function isBlank(value: FieldValue): boolean {
  return !value || value.trim() === "";
}

/**
 * Decide which form fields to set from a GitHub preview.
 *
 * Suggestions only fill fields that are currently empty, so nothing the user
 * typed is overwritten. The one exception is a non-http(s) Repo URL (e.g. an
 * SSH `git@github.com:...` URL), which is replaced with the canonical https
 * URL because the API only accepts http(s) URLs on save.
 */
export function planPreviewFill(
  current: PreviewFormState,
  preview: GitHubRepoPreview,
): Array<[PreviewField, string]> {
  const plan: Array<[PreviewField, string]> = [];
  for (const field of FILL_IF_EMPTY) {
    const suggestion = preview[field];
    if (isBlank(current[field]) && suggestion && suggestion.trim() !== "") {
      plan.push([field, suggestion]);
    }
  }
  const repoUrl = current.repo_url?.trim() ?? "";
  if (repoUrl && !/^https?:\/\//i.test(repoUrl) && preview.repo_url) {
    plan.push(["repo_url", preview.repo_url]);
  }
  return plan;
}
