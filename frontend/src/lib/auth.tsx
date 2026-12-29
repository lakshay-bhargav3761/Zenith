import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { ApiError, get, post } from "./api";
import { ACTIVE_KEY, setActiveMarker } from "./focusStore";
import type { Me } from "./types";
import { applyTheme } from "./theme";
import { clearUploads } from "./uploadQueue";

interface AuthCtx {
  me: Me | null;
  loading: boolean;
  /** The server could not be reached, so it is not known yet whether the user is signed in. */
  unreachable: boolean;
  /** The student chose to sign out (as opposed to a session that ran out). */
  signedOut: boolean;
  refresh: () => Promise<unknown>;
  setMe: (m: Me) => void;
  logout: () => Promise<void>;
}

/** Drop everything loaded for the previous account. "me" itself stays, because the provider is watching that entry. */
function forgetAccountData(qc: QueryClient) {
  clearUploads();
  qc.removeQueries({ predicate: (x) => x.queryKey[0] !== "me" });
  qc.getMutationCache().clear();
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const q = useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await get<Me>("/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
    retry: (n, e) => !(e instanceof ApiError) && n < 2,
    // The server could not be reached, so it is not known who this is: keep asking until it answers.
    refetchInterval: (x) => (x.state.data === undefined && x.state.errorUpdateCount > 0 ? 4000 : false),
  });
  const me = q.data ?? null;
  const signedOut = useRef(false);

  useEffect(() => {
    if (me) applyTheme(me.preferences.theme, me.preferences.reduced_motion);
  }, [me?.preferences.theme, me?.preferences.reduced_motion]);

  // Remember the active session on this device, and follow a start or submit made in another tab.
  useEffect(() => {
    if (q.data !== undefined) setActiveMarker(q.data?.active_practice_id ?? null);
  }, [q.data]);
  useEffect(() => {
    const h = (e: StorageEvent) => {
      if (e.key !== ACTIVE_KEY) return;
      void qc.invalidateQueries({ queryKey: ["me"] });
      void qc.invalidateQueries({ queryKey: ["practice-session"] });
    };
    window.addEventListener("storage", h);
    return () => window.removeEventListener("storage", h);
  }, [qc]);

  const value: AuthCtx = {
    me,
    loading: q.isLoading,
    unreachable: q.data === undefined && q.errorUpdateCount > 0,
    signedOut: signedOut.current,
    refresh: () => qc.invalidateQueries({ queryKey: ["me"] }),
    setMe: (m) => {
      signedOut.current = false;
      if (qc.getQueryData<Me | null>(["me"])?.user.id !== m.user.id) forgetAccountData(qc);
      qc.setQueryData(["me"], m);
    },
    // A failed sign-out is reported to the caller: the session would still be open on the server.
    logout: async () => {
      await post("/auth/logout");
      signedOut.current = true;
      qc.setQueryData(["me"], null);
      forgetAccountData(qc);
    },
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}

/** Where a signed-in user should land, given verification and onboarding state. */
export function homeFor(me: Me | null): string {
  if (!me) return "/login";
  if (!me.user.email_verified) return "/verify-email";
  if (!me.profile.onboarding_completed) return "/onboarding";
  return "/dashboard";
}
