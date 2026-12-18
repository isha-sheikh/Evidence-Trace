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

const DEFAULT_GET_TTL_MS = 20_000;
const MAX_STALE_PEEK_MS = 180_000;
const DEFAULT_REQUEST_TIMEOUT_MS = 45_000;
const AUTH_REQUEST_TIMEOUT_MS = 70_000;
const LONG_REQUEST_TIMEOUT_MS = 90_000;
const REFRESH_TIMEOUT_MS = 35_000;
const TRANSIENT_STATUS_CODES = new Set([502, 503, 504]);
const COLD_START_SAFE_POST_PATHS = new Set([
  "/auth/login",
  "/auth/verify-email",
  "/auth/resend-verification",
  "/auth/forgot-password",
]);

let warmInFlight: Promise<boolean> | null = null;
let lastWarmSuccessAt = 0;

export async function warmBackend(force = false): Promise<boolean> {
  if (!force && Date.now() - lastWarmSuccessAt < 45_000) {
    return true;
  }
  if (warmInFlight) return warmInFlight;
  warmInFlight = (async () => {
    const healthUrl = RAW_API_ORIGIN ? `${RAW_API_ORIGIN}/health` : "/health";
    try {
      const res = await fetchWithTimeout(healthUrl, { method: "GET", cache: "no-store" }, AUTH_REQUEST_TIMEOUT_MS);
      if (res.ok) {
        lastWarmSuccessAt = Date.now();
        return true;
      }
      return false;
    } catch {
      return false;
    } finally {
      warmInFlight = null;
    }
  })();
  return warmInFlight;
}

interface CacheEntry<T = unknown> {
  value: T;
  headers?: Headers;
  storedAt: number;
}

const responseCache = new Map<string, CacheEntry>();
const inFlightGets = new Map<string, Promise<{ data: unknown; headers: Headers }>>();

function parseJwtClaims(token: string): { sub?: string; role?: string; exp?: number } | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    return JSON.parse(atob(padded)) as { sub?: string; role?: string; exp?: number };
  } catch {
    return null;
  }
}

function getCacheScope(): string {
  const token = getStoredToken();
  if (!token) return "anon";
  const claims = parseJwtClaims(token);
  if (!claims?.sub) return "anon";
  return `${claims.sub}:${claims.role || ""}`;
}

function scopedCacheKey(path: string): string {
  return `${getCacheScope()}::${path}`;
}

export function clearApiCache(prefixes?: string[]): void {
  if (!prefixes || prefixes.length === 0) {
    responseCache.clear();
    return;
  }
  const scopePrefix = `${getCacheScope()}::`;
  for (const key of Array.from(responseCache.keys())) {
    const path = key.startsWith(scopePrefix) ? key.slice(scopePrefix.length) : key.split("::")[1] || "";
    if (prefixes.some((p) => path.startsWith(p))) {
      responseCache.delete(key);
    }
  }
}

function invalidateCacheForMutation(path: string): void {
  if (path.startsWith("/telemetry") || path.startsWith("/auth/logout")) return;
  if (path.startsWith("/notifications")) {
    clearApiCache(["/notifications", "/dashboard"]);
    return;
  }
  if (path.startsWith("/cases")) {
    clearApiCache(["/cases", "/dashboard", "/evidence", "/approvals", "/notifications", "/audit"]);
    return;
  }
  if (path.startsWith("/evidence")) {
    clearApiCache(["/evidence", "/cases", "/dashboard", "/custody", "/verify", "/audit", "/blockchain"]);
    return;
  }
  if (path.startsWith("/custody")) {
    clearApiCache(["/custody", "/evidence", "/dashboard", "/notifications", "/audit", "/blockchain"]);
    return;
  }
  if (path.startsWith("/verify")) {
    clearApiCache(["/verify", "/dashboard", "/notifications", "/audit", "/blockchain"]);
    return;
  }
  if (path.startsWith("/approvals")) {
    clearApiCache(["/approvals", "/cases", "/evidence", "/dashboard", "/notifications", "/users/admin"]);
    return;
  }
  if (path.startsWith("/users")) {
    clearApiCache(["/users", "/cases", "/dashboard", "/audit"]);
    return;
  }
  clearApiCache();
}

export function isRequestAborted(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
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
    responseCache.clear();
  } else {
    const prev = getStoredToken();
    sessionStorage.setItem(TOKEN_KEY, token);
    if (prev !== token) {
      const prevClaims = prev ? parseJwtClaims(prev) : null;
      const nextClaims = parseJwtClaims(token);
      if (prevClaims?.sub !== nextClaims?.sub || prevClaims?.role !== nextClaims?.role) {
        responseCache.clear();
      }
    }
    setSessionHint(true);
  }
}

function parseJwtExpMs(token: string): number | null {
  const payload = parseJwtClaims(token);
  return payload && typeof payload.exp === "number" ? payload.exp * 1000 : null;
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

export interface ApiGetOptions {
  ttlMs?: number;
  force?: boolean;
  signal?: AbortSignal;
  timeoutMs?: number;
}

function sleep(ms: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      },
      { once: true }
    );
  });
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number,
  callerSignal?: AbortSignal | null
): Promise<Response> {
  const controller = new AbortController();
  let timedOut = false;
  const onCallerAbort = () => controller.abort();
  if (callerSignal) {
    if (callerSignal.aborted) {
      controller.abort();
    } else {
      callerSignal.addEventListener("abort", onCallerAbort, { once: true });
    }
  }
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err) {
    if (timedOut && !callerSignal?.aborted) {
      throw new ApiError(504, "Server took too long to respond (backend may be waking up). Please retry.");
    }
    if (callerSignal?.aborted || (err instanceof DOMException && err.name === "AbortError")) {
      throw new DOMException("Aborted", "AbortError");
    }
    throw new ApiError(0, "Unable to reach the backend server. Please check your connection and retry.");
  } finally {
    clearTimeout(timer);
    callerSignal?.removeEventListener("abort", onCallerAbort);
  }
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
        const res = await fetchWithTimeout(
          `${API_BASE}/auth/refresh`,
          {
            method: "POST",
            credentials: "include",
          },
          REFRESH_TIMEOUT_MS
        );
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

async function fetchWithAuthRetry(
  path: string,
  options: RequestInit,
  allowRetry = true,
  timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS
): Promise<Response> {
  const method = (options.method || "GET").toUpperCase();
  const isIdempotentGet = method === "GET" || method === "HEAD";
  const isSafeGatewayRetryPost = method === "POST" && COLD_START_SAFE_POST_PATHS.has(path);
  const maxTransientAttempts = isIdempotentGet ? 3 : isSafeGatewayRetryPost ? 2 : 1;

  for (let attempt = 0; attempt < maxTransientAttempts; attempt++) {
    if (options.signal?.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }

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

    let res: Response;
    try {
      res = await fetchWithTimeout(
        `${API_BASE}${path}`,
        {
          ...options,
          credentials: "include",
          headers,
        },
        timeoutMs,
        options.signal
      );
    } catch (err) {
      if (
        isRequestAborted(err) ||
        attempt >= maxTransientAttempts - 1 ||
        (isSafeGatewayRetryPost && err instanceof ApiError && err.status === 504)
      ) {
        throw err;
      }
      await sleep(700 * (attempt + 1), options.signal);
      continue;
    }

    if (TRANSIENT_STATUS_CODES.has(res.status) && attempt < maxTransientAttempts - 1) {
      if (isSafeGatewayRetryPost && res.status === 504) {
        return res;
      }
      await sleep((isSafeGatewayRetryPost ? 2000 : 700) * (attempt + 1), options.signal);
      continue;
    }

    if (res.status === 401 && allowRetry && !SKIP_REFRESH_PATHS.has(path)) {
      const newToken = await refreshAccessToken();
      if (newToken) {
        return fetchWithAuthRetry(path, options, false, timeoutMs);
      }
      setStoredToken(null);
      sessionStorage.setItem(SESSION_EXPIRED_NOTICE_KEY, "Your session expired or became invalid. Please sign in again.");
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
    }
    return res;
  }

  throw new ApiError(504, "Request timed out. Please retry.");
}

async function parseErrorResponse(res: Response, fallbackPrefix = "Request failed"): Promise<ApiError> {
  let detail = `${fallbackPrefix} (${res.status})`;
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
  return new ApiError(res.status, detail);
}

async function request<T>(path: string, options: RequestInit = {}, timeoutMs?: number): Promise<T> {
  const isAuthEndpoint = path.startsWith("/auth/");
  const effectiveTimeout =
    timeoutMs ??
    (options.body instanceof FormData
      ? LONG_REQUEST_TIMEOUT_MS
      : isAuthEndpoint
        ? AUTH_REQUEST_TIMEOUT_MS
        : DEFAULT_REQUEST_TIMEOUT_MS);
  const res = await fetchWithAuthRetry(path, options, true, effectiveTimeout);
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  if ((options.method || "GET").toUpperCase() !== "GET") {
    invalidateCacheForMutation(path);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

async function fetchGetAndCache<T>(path: string, opts?: ApiGetOptions): Promise<{ data: T; headers: Headers }> {
  const ttlMs = opts?.ttlMs ?? DEFAULT_GET_TTL_MS;
  const key = scopedCacheKey(path);
  const cached = responseCache.get(key) as CacheEntry<T> | undefined;
  if (!opts?.force && cached && ttlMs > 0 && Date.now() - cached.storedAt < ttlMs && cached.headers) {
    return { data: cached.value, headers: cached.headers };
  }

  const runFetch = (): Promise<{ data: unknown; headers: Headers }> => {
    const existing = !opts?.force ? inFlightGets.get(key) : undefined;
    if (existing) {
      return existing;
    }
    const promise = (async () => {
      const res = await fetchWithAuthRetry(
        path,
        { method: "GET" },
        true,
        opts?.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS
      );
      if (!res.ok) {
        throw await parseErrorResponse(res);
      }
      const data = res.status === 204 ? undefined : ((await res.json()) as T);
      const result = { data, headers: res.headers };
      if (ttlMs > 0 || opts?.force) {
        responseCache.set(key, { value: data, headers: res.headers, storedAt: Date.now() });
      }
      return result;
    })().finally(() => {
      if (inFlightGets.get(key) === promise) {
        inFlightGets.delete(key);
      }
    });
    inFlightGets.set(key, promise);
    return promise;
  };

  const promise = runFetch();
  if (!opts?.signal) {
    return promise as Promise<{ data: T; headers: Headers }>;
  }
  if (opts.signal.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  return await new Promise<{ data: T; headers: Headers }>((resolve, reject) => {
    const onAbort = () => reject(new DOMException("Aborted", "AbortError"));
    opts.signal?.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (res) => {
        opts.signal?.removeEventListener("abort", onAbort);
        resolve(res as { data: T; headers: Headers });
      },
      (err) => {
        opts.signal?.removeEventListener("abort", onAbort);
        reject(err);
      }
    );
  });
}

export const api = {
  peek: <T>(path: string, maxAgeMs = MAX_STALE_PEEK_MS): T | undefined => {
    const cached = responseCache.get(scopedCacheKey(path)) as CacheEntry<T> | undefined;
    if (!cached) return undefined;
    if (Date.now() - cached.storedAt > maxAgeMs) return undefined;
    return cached.value;
  },
  peekWithHeaders: <T>(path: string, maxAgeMs = MAX_STALE_PEEK_MS): { data: T; headers: Headers } | undefined => {
    const cached = responseCache.get(scopedCacheKey(path)) as CacheEntry<T> | undefined;
    if (!cached || !cached.headers) return undefined;
    if (Date.now() - cached.storedAt > maxAgeMs) return undefined;
    return { data: cached.value, headers: cached.headers };
  },
  invalidate: (prefixes?: string[]) => clearApiCache(prefixes),
  get: async <T>(path: string, opts?: ApiGetOptions): Promise<T> => {
    const res = await fetchGetAndCache<T>(path, opts);
    return res.data;
  },
  getWithHeaders: async <T>(path: string, opts?: ApiGetOptions): Promise<{ data: T; headers: Headers }> => {
    return fetchGetAndCache<T>(path, opts);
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
    const res = await fetchWithAuthRetry(path, { method: "GET" }, true, LONG_REQUEST_TIMEOUT_MS);
    if (!res.ok) {
      throw await parseErrorResponse(res, "Download failed");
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
