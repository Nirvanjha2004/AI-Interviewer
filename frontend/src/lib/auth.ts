// Callback accounts: email + password, opaque bearer token kept in localStorage.

export interface AuthUser {
  id: string;
  email: string;
  created_at: number;
  /** Full name, when the login provider knows it (Clerk / Google). */
  name?: string;
}

/** What to call the person: their name, else the part of the email before the @. */
export function displayName(user: AuthUser): string {
  return user.name?.trim() || user.email.split("@")[0] || "there";
}

/** For a greeting: "Alex" from "Alex Chen" or from "alex.chen@…". */
export function firstName(user: AuthUser): string {
  const first = displayName(user).split(/[\s._-]+/).filter(Boolean)[0] ?? "there";
  return first.charAt(0).toUpperCase() + first.slice(1);
}

export function initialsOf(user: AuthUser): string {
  const parts = displayName(user).split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

export interface AuthSession {
  token: string;
  user: AuthUser;
}

const TOKEN_KEY = "callback.token";
let memoryToken: string | null = null; // fallback when localStorage is unavailable

function storage(): Storage | null {
  try {
    // Some runtimes (e.g. Node without --localstorage-file) expose a stub without methods.
    return typeof localStorage !== "undefined" && typeof localStorage?.getItem === "function"
      ? localStorage
      : null;
  } catch {
    return null;
  }
}

export const tokenStore = {
  get(): string | null {
    return storage()?.getItem(TOKEN_KEY) ?? memoryToken;
  },
  set(token: string): void {
    memoryToken = token;
    storage()?.setItem(TOKEN_KEY, token);
  },
  clear(): void {
    memoryToken = null;
    storage()?.removeItem(TOKEN_KEY);
  },
};

// ── Clerk ───────────────────────────────────────────────────────────────
// Clerk tokens live for 60 seconds, so pages hold a stable stand-in ("clerk:<user id>")
// and the real token is fetched for each request.

const CLERK_PREFIX = "clerk:";
let clerkTokenGetter: (() => Promise<string | null>) | null = null;

export function clerkSessionToken(clerkUserId: string): string {
  return `${CLERK_PREFIX}${clerkUserId}`;
}

export function setClerkTokenGetter(getter: (() => Promise<string | null>) | null): void {
  clerkTokenGetter = getter;
}

export async function authHeaders(token: string | null | undefined): Promise<Record<string, string>> {
  if (token?.startsWith(CLERK_PREFIX)) {
    const fresh = clerkTokenGetter ? await clerkTokenGetter().catch(() => null) : null;
    return fresh ? { Authorization: `Bearer ${fresh}` } : {};
  }
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function errorMessage(res: Response, fallback: string): Promise<string> {
  const body = await res.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  return fallback;
}

async function credentials(apiBaseUrl: string, path: string, email: string, password: string): Promise<AuthSession> {
  const res = await fetch(`${apiBaseUrl}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error(await errorMessage(res, "Something went wrong. Please try again."));
  return (await res.json()) as AuthSession;
}

export function signup(apiBaseUrl: string, email: string, password: string): Promise<AuthSession> {
  return credentials(apiBaseUrl, "/api/auth/signup", email, password);
}

export function login(apiBaseUrl: string, email: string, password: string): Promise<AuthSession> {
  return credentials(apiBaseUrl, "/api/auth/login", email, password);
}

export async function logout(apiBaseUrl: string, token: string): Promise<void> {
  await fetch(`${apiBaseUrl}/api/auth/logout`, { method: "POST", headers: await authHeaders(token) });
}

/** The logged-in user, or null if the token is missing, expired or revoked. */
export async function fetchMe(apiBaseUrl: string, token: string | null): Promise<AuthUser | null> {
  if (!token) return null;
  const res = await fetch(`${apiBaseUrl}/api/auth/me`, { headers: await authHeaders(token) });
  if (!res.ok) return null;
  return (await res.json()) as AuthUser;
}
