import { ClerkProvider } from "@clerk/react";
import type { ReactNode } from "react";
import { ClerkSessionProvider } from "./lib/clerkSession";
import { API_BASE_URL, CLERK_PUBLISHABLE_KEY } from "./lib/config";

/**
 * Google login through Clerk. Kept in its own file so main.tsx can load it only when a
 * Clerk key is set: without one, Clerk's code is never downloaded.
 * The backend needs CLERK_SECRET_KEY to accept its tokens.
 */
export function ClerkRoot({ children }: { children: ReactNode }) {
  return (
    <ClerkProvider publishableKey={CLERK_PUBLISHABLE_KEY} afterSignOutUrl="/">
      <ClerkSessionProvider apiBaseUrl={API_BASE_URL}>{children}</ClerkSessionProvider>
    </ClerkProvider>
  );
}
