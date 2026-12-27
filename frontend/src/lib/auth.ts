// Callback accounts: email + password, opaque bearer token kept in localStorage.

export interface AuthUser {
  id: string;
  email: string;
  created_at: number;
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

export function authHeaders(token: string | null | undefined): Record<string, string> {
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
  await fetch(`${apiBaseUrl}/api/auth/logout`, { method: "POST", headers: authHeaders(token) });
}

/** The logged-in user, or null if the token is missing, expired or revoked. */
export async function fetchMe(apiBaseUrl: string, token: string | null): Promise<AuthUser | null> {
  if (!token) return null;
  const res = await fetch(`${apiBaseUrl}/api/auth/me`, { headers: authHeaders(token) });
  if (!res.ok) return null;
  return (await res.json()) as AuthUser;
}
