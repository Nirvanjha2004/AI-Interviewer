import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { AuthDialog } from "../components/AuthDialog";
import { AuthSession, AuthUser, fetchMe, logout, tokenStore } from "./auth";

export type AuthMode = "login" | "signup";

export interface SessionValue {
  apiBaseUrl: string;
  /** Which login is on: Clerk (Google) when a Clerk key is set, else email + password. */
  provider: "clerk" | "password";
  /** Only set while the token belongs to a known user. */
  token: string | null;
  user: AuthUser | null;
  /** False until the stored token has been checked, so pages do not flash the guest view. */
  ready: boolean;
  openAuth: (mode: AuthMode) => void;
  signOut: () => Promise<void>;
  /** Clerk's own profile screen (name, photo, connected Google account). Not offered for password login. */
  manageAccount?: () => void;
  /** Password login only: sign in with a session returned by the server (used by the Sign in page's form). */
  acceptSession?: (session: AuthSession) => void;
}

export const SessionContext = createContext<SessionValue | null>(null);

export function SessionProvider({ apiBaseUrl, children }: { apiBaseUrl: string; children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => tokenStore.get());
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(false);
  const [authOpen, setAuthOpen] = useState<AuthMode | null>(null);

  useEffect(() => {
    let alive = true;
    void fetchMe(apiBaseUrl, token).then((me) => {
      if (!alive) return;
      setUser(me);
      if (token && !me) {
        tokenStore.clear(); // expired or revoked
        setToken(null);
      }
      setReady(true);
    });
    return () => {
      alive = false;
    };
  }, [apiBaseUrl, token]);

  const signOut = useCallback(async () => {
    if (token) await logout(apiBaseUrl, token).catch(() => undefined);
    tokenStore.clear();
    setToken(null);
    setUser(null);
  }, [apiBaseUrl, token]);

  const acceptSession = useCallback((session: AuthSession) => {
    tokenStore.set(session.token);
    setToken(session.token);
    setUser(session.user);
    setAuthOpen(null);
  }, []);

  const value = useMemo<SessionValue>(
    () => ({
      apiBaseUrl, provider: "password", token: user ? token : null, user, ready,
      openAuth: setAuthOpen, signOut, acceptSession,
    }),
    [apiBaseUrl, token, user, ready, signOut, acceptSession]
  );

  return (
    <SessionContext.Provider value={value}>
      {children}
      {authOpen && (
        <AuthDialog
          apiBaseUrl={apiBaseUrl}
          initialMode={authOpen}
          onClose={() => setAuthOpen(null)}
          onAuthed={acceptSession}
        />
      )}
    </SessionContext.Provider>
  );
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionProvider>.");
  return value;
}
