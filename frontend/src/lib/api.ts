const RAW_API_ORIGIN = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");
const API_BASE = (RAW_API_ORIGIN.endsWith("/api/v1") ? RAW_API_ORIGIN : `${RAW_API_ORIGIN}/api/v1`);
const TOKEN_KEY = "evidencetrace_token";
const SESSION_HINT_KEY = "evidencetrace_has_session";
export const SESSION_EXPIRED_EVENT = "evidencetrace:session-expired";
export const SESSION_EXPIRED_NOTICE_KEY = "evidencetrace_session_notice";
export const NOTIFICATIONS_UPDATED_EVENT = "evidencetrace:notifications-updated";

export function notifyNotificationsUpdated(): void {
  window.dispatchEvent(new CustomEvent(NOTIFICATIONS_UPDATED_EVENT));
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export function hasSessionHint(): boolean {
  try {
    return localStorage.getItem(SESSION_HINT_KEY) === "1";
  } catch {
    return false;
  }
}

export function setSessionHint(active: boolean): void {
  try {
    if (active) {
      localStorage.setItem(SESSION_HINT_KEY, "1");
    } else {
      localStorage.removeItem(SESSION_HINT_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function getStoredToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (!token) {
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
  } else {
    sessionStorage.setItem(TOKEN_KEY, token);
    setSessionHint(true);
  }
}

function parseJwtExpMs(token: string): number | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const json = atob(padded);
    const payload = JSON.parse(json) as { exp?: number };
    return typeof payload.exp === "number" ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

function isTokenExpiringSoon(token: string, bufferMs = 45_000): boolean {
  const expMs = parseJwtExpMs(token);
  if (expMs === null) return true;
  return expMs - Date.now() <= bufferMs;
}

const authChannel =
  typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("evidencetrace_auth") : null;

if (authChannel) {
  authChannel.onmessage = (evt: MessageEvent<{ type: string; token?: string }>) => {
    if (evt.data?.type === "token_refreshed" && evt.data.token) {
      setStoredToken(evt.data.token);
    } else if (evt.data?.type === "logged_out") {
      setStoredToken(null);
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
    }
  };
}

let activeRefreshPromise: Promise<string | null> | null = null;
let lastRefreshedAtMs = 0;

export function broadcastLogout(): void {
  authChannel?.postMessage({ type: "logged_out" });
}

export async function refreshAccessToken(): Promise<string | null> {
  if (activeRefreshPromise) return activeRefreshPromise;
  activeRefreshPromise = (async () => {
    const doRefresh = async (): Promise<string | null> => {
      // If another tab just updated session token moments ago, reuse it cleanly
      const current = getStoredToken();
      if (current && !isTokenExpiringSoon(current, 30_000) && Date.now() - lastRefreshedAtMs < 5000) {
        return current;
      }
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, {
          method: "POST",
          credentials: "include",
        });
        if (!res.ok) {
          setStoredToken(null);
          setSessionHint(false);
          return null;
        }
        const data = (await res.json()) as { access_token?: string };
        if (data.access_token) {
          lastRefreshedAtMs = Date.now();
          setStoredToken(data.access_token);
          authChannel?.postMessage({ type: "token_refreshed", token: data.access_token });
          return data.access_token;
        }
        setStoredToken(null);
        return null;
      } catch {
        return null;
      }
    };

    try {
      const navLocks = (navigator as Navigator & { locks?: { request: <T>(name: string, cb: () => Promise<T>) => Promise<T> } }).locks;
      if (navLocks?.request) {
        return await navLocks.request("evidencetrace_refresh_lock", doRefresh);
      }
      return await doRefresh();
    } finally {
      activeRefreshPromise = null;
    }
  })();
  return activeRefreshPromise;
}

const SKIP_REFRESH_PATHS = new Set([
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/verify-email",
  "/auth/resend-verification",
  "/auth/forgot-password",
  "/auth/reset-password",
]);

async function fetchWithAuthRetry(path: string, options: RequestInit, allowRetry = true): Promise<Response> {
  let token = getStoredToken();
  // Proactively refresh expiring/expired access token before hitting protected API
  if (token && allowRetry && !SKIP_REFRESH_PATHS.has(path) && isTokenExpiringSoon(token)) {
    const refreshed = await refreshAccessToken();
    token = refreshed || getStoredToken();
  }

  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });

  if (res.status === 401 && allowRetry && !SKIP_REFRESH_PATHS.has(path)) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      return fetchWithAuthRetry(path, options, false);
    }
    setStoredToken(null);
    sessionStorage.setItem(SESSION_EXPIRED_NOTICE_KEY, "Your session expired or became invalid. Please sign in again.");
    window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
  }
  return res;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetchWithAuthRetry(path, options, true);

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data.detail) && data.detail[0]?.msg) {
        detail = data.detail.map((d: { msg: string }) => d.msg).join("; ");
      }
    } catch {
      // ignore non-JSON error
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path, { method: "GET" }),
  getWithHeaders: async <T>(path: string): Promise<{ data: T; headers: Headers }> => {
    const res = await fetchWithAuthRetry(path, { method: "GET" }, true);
    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      try {
        const d = await res.json();
        detail = d.detail || detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, detail);
    }
    return { data: (await res.json()) as T, headers: res.headers };
  },
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  downloadBlob: async (path: string): Promise<{ blob: Blob; filename: string; sha256: string | null }> => {
    const res = await fetchWithAuthRetry(path, { method: "GET" }, true);
    if (!res.ok) {
      let detail = `Download failed (${res.status})`;
      try {
        const d = await res.json();
        detail = d.detail || detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, detail);
    }
    const disp = res.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="([^"]+)"/);
    return {
      blob: await res.blob(),
      filename: match ? match[1] : "evidence-artifact",
      sha256: res.headers.get("X-Evidence-SHA256"),
    };
  },
};
