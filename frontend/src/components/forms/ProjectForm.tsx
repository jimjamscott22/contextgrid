import { useId } from "react";
import { useForm } from "react-hook-form";
import { useMutation } from "@tanstack/react-query";
import { useSidebarProjects } from "@/hooks/useSidebarProjects";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  PROJECT_STATUSES,
  PROJECT_TYPES,
  SCOPE_SIZES,
  projectTypeLabel,
  type ProjectInput,
} from "@/lib/api/types";
import { Input, Select, Textarea } from "@/components/ui/Input";
import { Button } from "@/components/ui/Button";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api/endpoints";
import { planPreviewFill } from "@/lib/githubPreview";

const projectSchema = z.object({
  name: z.string().min(1, "Name is required").max(255),
  description: z.string().optional().nullable(),
  status: z.enum(["idea", "active", "paused", "archived"]),
  project_type: z.enum(PROJECT_TYPES).nullable().optional(),
  primary_language: z.string().nullable().optional(),
  project_group: z.string().trim().max(100).nullable().optional(),
  stack: z.string().nullable().optional(),
  repo_url: z.string().nullable().optional(),
  local_path: z.string().nullable().optional(),
  scope_size: z.enum(["tiny", "medium", "long-haul"]).nullable().optional(),
  learning_goal: z.string().nullable().optional(),
  package_manager: z.string().nullable().optional(),
  progress: z.coerce.number().int().min(0).max(100),
});

/** Raw form field values, before zod parsing (e.g. `progress` is not yet coerced). */
type ProjectFormInput = z.input<typeof projectSchema>;
/** Parsed, validated values handed to the submit handler. */
export type ProjectFormValues = z.output<typeof projectSchema>;

interface ProjectFormProps {
  defaultValues?: Partial<ProjectFormValues>;
  onSubmit: (values: ProjectInput) => void | Promise<void>;
  submitting?: boolean;
  submitLabel?: string;
  onCancel?: () => void;
}

export function ProjectForm({
  defaultValues,
  onSubmit,
  submitting,
  submitLabel = "Save",
  onCancel,
}: ProjectFormProps) {
  const groupListId = useId();
  const repoUrlId = useId();
  const { toast } = useToast();
  const { data } = useSidebarProjects();
  const groupNames = Array.from(new Set(
    (data?.projects ?? []).map((p) => p.project_group?.trim()).filter((g): g is string => Boolean(g))
  )).sort((a, b) => a.localeCompare(b));
  const form = useForm<ProjectFormInput, unknown, ProjectFormValues>({
    resolver: zodResolver(projectSchema),
    defaultValues: {
      name: "",
      description: "",
      status: "idea",
      project_type: null,
      primary_language: "",
      project_group: "",
      stack: "",
      repo_url: "",
      local_path: "",
      scope_size: null,
      learning_goal: "",
      package_manager: "",
      progress: 0,
      ...defaultValues,
    },
  });

  const repoUrl = form.watch("repo_url") ?? "";

  const previewMut = useMutation({
    mutationFn: (url: string) => api.githubPreview(url),
    onSuccess: (preview, requestedUrl) => {
      // The URL stays editable while fetching; don't apply repo A's data to repo B.
      if ((form.getValues("repo_url") ?? "").trim() !== requestedUrl) {
        toast("Repo URL changed during fetch — click Fetch again");
        return;
      }
      const plan = planPreviewFill(form.getValues(), preview);
      for (const [field, value] of plan) {
        form.setValue(field, value, { shouldDirty: true });
      }
      // Count suggested fields filled; the repo URL rewrite is not a "fill".
      const filled = plan.filter(([field]) => field !== "repo_url").length;
      if (filled > 0) {
        toast(`Filled ${filled} field${filled === 1 ? "" : "s"} from GitHub`, "success");
      } else {
        toast("Nothing to fill — fields already set");
      }
    },
    onError: (e) => toast((e as Error).message, "error"),
  });

  const fetchFromGitHub = () => {
    const url = repoUrl.trim();
    if (url && !previewMut.isPending) previewMut.mutate(url);
  };

  const submit = form.handleSubmit(async (values) => {
    const cleaned: ProjectInput = {
      ...values,
      description: values.description || null,
      primary_language: values.primary_language || null,
      project_group: values.project_group?.trim() || null,
      stack: values.stack || null,
      repo_url: values.repo_url || null,
      local_path: values.local_path || null,
      learning_goal: values.learning_goal || null,
      package_manager: values.package_manager?.trim() || null,
      project_type: values.project_type || null,
      scope_size: values.scope_size || null,
    };
    await onSubmit(cleaned);
  });

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Name" error={form.formState.errors.name?.message}>
          <Input {...form.register("name")} autoFocus />
        </Field>
        <Field label="Status">
          <Select {...form.register("status")}>
            {PROJECT_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Type">
          <Select
            {...form.register("project_type", {
              setValueAs: (v) => (v === "" ? null : v),
            })}
          >
            <option value="">—</option>
            {PROJECT_TYPES.map((s) => (
              <option key={s} value={s}>
                {projectTypeLabel(s)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Scope">
          <Select
            {...form.register("scope_size", {
              setValueAs: (v) => (v === "" ? null : v),
            })}
          >
            <option value="">—</option>
            {SCOPE_SIZES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Primary language">
          <Input {...form.register("primary_language")} placeholder="e.g. Python" />
        </Field>
        <Field label="Group" error={form.formState.errors.project_group?.message}>
          <Input {...form.register("project_group")} list={groupListId} maxLength={100} placeholder="e.g. Work, Learning, Personal" />
          <datalist id={groupListId}>
            {groupNames.map((name) => <option key={name} value={name} />)}
          </datalist>
        </Field>
        <Field label="Package manager">
          <Input
            {...form.register("package_manager")}
            placeholder="e.g. npm, pnpm, uv, cargo"
          />
        </Field>

        <Field label="Stack">
          <Input {...form.register("stack")} placeholder="e.g. FastAPI + React" />
        </Field>

        <div className="space-y-1.5">
          <label htmlFor={repoUrlId} className="cg-label block">
            Repo URL
          </label>
          <div className="flex gap-2">
            <Input id={repoUrlId} {...form.register("repo_url")} placeholder="https://..." />
            <Button
              variant="outline"
              size="sm"
              className="h-9 shrink-0"
              aria-label="Fetch details from GitHub"
              title="Fill empty fields from this GitHub repo"
              disabled={!repoUrl.trim() || previewMut.isPending}
              onClick={fetchFromGitHub}
            >
              {previewMut.isPending ? "Fetching…" : "Fetch"}
            </Button>
          </div>
        </div>
        <Field label="Local path">
          <Input {...form.register("local_path")} placeholder="/home/you/code/..." />
        </Field>

        <Field label="Progress (%)" error={form.formState.errors.progress?.message}>
          <Input
            type="number"
            min={0}
            max={100}
            {...form.register("progress", { valueAsNumber: true })}
          />
        </Field>
      </div>

      <Field label="Description">
        <Textarea rows={3} {...form.register("description")} />
      </Field>

      <Field label="Learning goal">
        <Textarea rows={2} {...form.register("learning_goal")} />
      </Field>

      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button type="button" variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button type="submit" disabled={submitting}>
          {submitting ? "Saving..." : submitLabel}
        </Button>
      </div>
    </form>
  );
}

function Field({
  label,
  error,
  children,
}: {
  label: string;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block space-y-1.5">
      <span className="cg-label">{label}</span>
      {children}
      {error && <span className="block text-xs text-danger">{error}</span>}
    </label>
  );
}
