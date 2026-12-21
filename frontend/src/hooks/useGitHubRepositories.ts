import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { qk } from "@/lib/api/keys";
import type { GitHubRepositoryList } from "@/lib/api/types";

const CACHE_TIME = 300_000;

export function isRepositoryAccessError(error: unknown): boolean {
  return error instanceof ApiError && [401, 403, 503].includes(error.status);
}

/** Mount only while the browser dialog is open. */
export function useGitHubRepositories() {
  const queryClient = useQueryClient();
  return useQuery<GitHubRepositoryList | null>({
    queryKey: qk.githubRepositories,
    queryFn: async ({ signal }) => {
      try {
        return await api.githubRepositories(signal);
      } catch (error) {
        if (isRepositoryAccessError(error) && !signal.aborted) {
          // Clear private names immediately and leave the query stale for reopening.
          queryClient.setQueryData(qk.githubRepositories, null, { updatedAt: 0 });
        }
        throw error;
      }
    },
    staleTime: CACHE_TIME,
    gcTime: CACHE_TIME,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    networkMode: "always",
  });
}
