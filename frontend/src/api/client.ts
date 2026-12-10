/**
 * Tiny fetch wrapper for our API.
 *
 * Token handling (see backend/app/api/auth.py):
 *  - The access token lives only in this module's memory (not localStorage), so a
 *    malicious script cannot read it from storage.
 *  - The refresh token is an httpOnly cookie the browser sends to /api/auth/* itself.
 *  - On a 401 we try one silent refresh, then repeat the request once.
 */

export type Role = "student" | "institute_admin" | "operator" | "reviewer" | "super_admin";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  preferred_language: string;
}

interface TokenResponse {
  access_token: string;
  expires_in: number;
  user: User;
}

/** Error codes match the keys under "errors" in the i18n files. */
export type ErrorCode =
  | "invalid_credentials"
  | "role_retired"
  | "email_taken"
  | "code_taken"
  | "admin_of_other_institution"
  | "not_institute_admin"
  | "rate_limited"
  | "validation"
  | "generic";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: ErrorCode,
    /** The server's "detail" (e.g. validation flags on a 422). Not shown raw to users. */
    public detail?: unknown,
  ) {
    super(code);
  }
}

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

function toErrorCode(status: number, detail: unknown): ErrorCode {
  if (status === 429) return "rate_limited";
  const known = ["invalid_credentials", "role_retired", "email_taken", "code_taken", "admin_of_other_institution", "not_institute_admin"];
  if (typeof detail === "string" && known.includes(detail)) return detail as ErrorCode;
  if (status === 422) return "validation";
  return "generic";
}

export async function apiFetch<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  // JSON bodies are strings; FormData (file uploads) sets its own multipart header.
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(path, { ...init, headers, credentials: "same-origin" });

  if (response.status === 401 && retry && !path.startsWith("/api/auth/")) {
    if (await refreshSession()) return apiFetch<T>(path, init, false);
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
    throw new ApiError(response.status, toErrorCode(response.status, body.detail), body.detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** GET a binary file (e.g. a page image) with the same auth, as an object URL. */
export async function apiBlobUrl(path: string, retry = true): Promise<string> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const response = await fetch(path, { headers, credentials: "same-origin" });
  if (response.status === 401 && retry && (await refreshSession())) return apiBlobUrl(path, false);
  if (!response.ok) throw new ApiError(response.status, "generic");
  return URL.createObjectURL(await response.blob());
}

let refreshPromise: Promise<User | null> | null = null;

/** Swap the refresh cookie for a new access token. Deduplicated so concurrent 401s
 *  never race and revoke each other's rotating refresh token. */
export async function refreshSession(): Promise<User | null> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const data = await apiFetch<TokenResponse>("/api/auth/refresh", { method: "POST" }, false);
      setAccessToken(data.access_token);
      return data.user;
    } catch {
      setAccessToken(null);
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

export async function login(email: string, password: string): Promise<User> {
  const data = await apiFetch<TokenResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setAccessToken(data.access_token);
  return data.user;
}

export async function register(body: {
  email: string;
  password: string;
  full_name: string;
  preferred_language: string;
}): Promise<User> {
  return apiFetch<User>("/api/auth/register", { method: "POST", body: JSON.stringify(body) });
}

export async function logout(): Promise<void> {
  await apiFetch<undefined>("/api/auth/logout", { method: "POST" });
  setAccessToken(null);
}
