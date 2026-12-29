import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { UNAUTHORIZED_EVENT } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { qk } from "@/lib/api/keys";
import type { Session } from "@/lib/api/types";

const SIGNED_OUT: Session = { auth_required: true, authenticated: false };

/** Sign-in state. The session itself is an HttpOnly cookie this code cannot read. */
export function useSession() {
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: qk.session, queryFn: api.session, staleTime: Infinity });

  useEffect(() => {
    // Any 401 means the cookie expired or API_TOKEN changed.
    const onUnauthorized = () => queryClient.setQueryData(qk.session, SIGNED_OUT);
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [queryClient]);

  /** Store the new state and drop everything cached under the old one. */
  const replaceSession = (session: Session) => {
    queryClient.setQueryData(qk.session, session);
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== qk.session[0] });
  };

  return {
    session: data,
    signIn: async (token: string) => replaceSession(await api.login(token)),
    signOut: async () => {
      await api.logout();
      replaceSession(SIGNED_OUT);
    },
  };
}
