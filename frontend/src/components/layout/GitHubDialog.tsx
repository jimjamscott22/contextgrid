import { useState, type RefObject } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { useGitHubRepositories, isRepositoryAccessError } from "@/hooks/useGitHubRepositories";
import { ApiError } from "@/lib/api/client";

interface GitHubDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  triggerRef: RefObject<HTMLButtonElement>;
}

export function GitHubDialog({ open, onOpenChange, triggerRef }: GitHubDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="GitHub repositories"
      description="Owned repositories visible to the configured GitHub token."
      className="flex max-h-[90dvh] flex-col overflow-hidden p-4 sm:p-6"
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        triggerRef.current?.focus();
      }}
    >
      {open && <RepositoryBrowser />}
    </Dialog>
  );
}

function RepositoryBrowser() {
  const [search, setSearch] = useState("");
  const query = useGitHubRepositories();
  const repositories = isRepositoryAccessError(query.error) ? undefined : query.data?.repositories;
  const term = search.trim().toLowerCase();
  const results = repositories?.filter((repo) => repo.name.toLowerCase().includes(term));
  const refresh = () => {
    if (!query.isFetching) void query.refetch({ cancelRefetch: false });
  };

  return (
    <div className="flex min-h-0 flex-col gap-3">
      <div className="flex shrink-0 items-center gap-2">
        <Input
          type="search"
          aria-label="Search repositories"
          placeholder="Search repositories…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="min-w-0 flex-1"
        />
        <Button variant="secondary" disabled={query.isFetching} onClick={refresh}>
          <RefreshCw size={15} aria-hidden="true" />
          Refresh
        </Button>
      </div>
      <div className="shrink-0 space-y-2">
        {query.isFetching && (
          <p role="status" className="text-sm text-fg-soft">
            {repositories ? "Refreshing repositories…" : "Loading repositories…"}
          </p>
        )}
        {query.isError && (
          <div role="alert" className="rounded-md border border-border bg-surface-alt p-3 text-sm text-fg">
            <p>{repositoryErrorMessage(query.error)}</p>
            {repositories && <p className="mt-1 text-fg-soft">Showing stale results from the last successful request.</p>}
            <Button variant="outline" size="sm" className="mt-2" disabled={query.isFetching} onClick={refresh}>
              Retry
            </Button>
          </div>
        )}
        {repositories && results && (
          <p role="status" className="text-xs text-fg-soft">
            {results.length} of {repositories.length} {repositories.length === 1 ? "repository" : "repositories"}
          </p>
        )}
      </div>
      <div className="min-h-0 overflow-y-auto overscroll-contain">
        {repositories && results && (
          repositories.length === 0 ? (
            <p className="py-6 text-center text-sm text-fg-soft">No owned repositories found. Check the configured token’s repository access.</p>
          ) : results.length === 0 ? (
            <div className="py-6 text-center text-sm text-fg-soft">
              <p>No matches</p>
              <Button variant="outline" size="sm" className="mt-2" onClick={() => setSearch("")}>Clear search</Button>
            </div>
          ) : (
            <ul aria-label="Repositories" className="divide-y divide-border rounded-md border border-border">
              {results.map((repo) => (
                <li key={repo.id} className="flex items-start gap-3 px-3 py-2.5">
                  <a
                    href={repo.html_url}
                    aria-label={`${repo.name} (opens in a new tab)`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex min-w-0 flex-1 items-start gap-2 break-words text-sm font-medium text-primary [overflow-wrap:anywhere]"
                  >
                    <span className="min-w-0">{repo.name}</span>
                    <ExternalLink size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                  </a>
                  <span className="shrink-0 rounded border border-border px-2 py-0.5 text-xs text-fg-soft">
                    {repo.private ? "Private" : "Public"}
                  </span>
                </li>
              ))}
            </ul>
          )
        )}
      </div>
    </div>
  );
}

function repositoryErrorMessage(error: Error): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "ContextGrid authentication failed. Check your ContextGrid access and try again.";
    return error.message;
  }
  return "Could not load GitHub repositories. Check your connection and try again.";
}
