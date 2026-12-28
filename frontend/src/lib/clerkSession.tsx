import { useAuth, useClerk, useUser } from "@clerk/react";
import { ReactNode, useEffect, useMemo } from "react";
import { AuthUser, clerkSessionToken, setClerkTokenGetter } from "./auth";
import { SessionContext, SessionValue } from "./session";

/** Session from Clerk (Google login). Must sit inside <ClerkProvider>. */
export function ClerkSessionProvider({ apiBaseUrl, children }: { apiBaseUrl: string; children: ReactNode }) {
  const { isLoaded, isSignedIn, userId, getToken } = useAuth();
  const { user: clerkUser } = useUser();
  const clerk = useClerk();

  // Set during render, not in an effect: pages fetch in their own effects, which run first.
  setClerkTokenGetter(isSignedIn ? () => getToken() : null);
  useEffect(() => () => setClerkTokenGetter(null), []);

  const user = useMemo<AuthUser | null>(() => {
    if (!isSignedIn || !userId) return null;
    return {
      id: userId,
      email: clerkUser?.primaryEmailAddress?.emailAddress ?? "",
      created_at: clerkUser?.createdAt ? clerkUser.createdAt.getTime() / 1000 : 0,
      name: clerkUser?.fullName ?? undefined,
    };
  }, [isSignedIn, userId, clerkUser]);

  const value = useMemo<SessionValue>(
    () => ({
      apiBaseUrl,
      provider: "clerk",
      token: userId && isSignedIn ? clerkSessionToken(userId) : null,
      user,
      ready: isLoaded,
      openAuth: (mode) => (mode === "signup" ? clerk.openSignUp() : clerk.openSignIn()),
      signOut: () => clerk.signOut(),
      manageAccount: () => clerk.openUserProfile(),
    }),
    [apiBaseUrl, userId, isSignedIn, user, isLoaded, clerk]
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
