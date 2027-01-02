import { storage } from "@/src/utils/storage";

const BASE = (process.env.EXPO_PUBLIC_BACKEND_URL || "http://localhost:8000").replace(/\/$/, "");
const TOKEN_KEY = "aa_token";
const GUEST_KEY = "aa_guest";
/** Default network timeout so auth/bootstrap never hangs forever on unreachable hosts. */
const DEFAULT_TIMEOUT_MS = 8000;

export async function getToken() {
  return storage.secureGet<string>(TOKEN_KEY, "");
}
export async function setToken(token: string) {
  return storage.secureSet(TOKEN_KEY, token);
}
export async function clearToken() {
  return storage.secureRemove(TOKEN_KEY);
}
export async function getGuestFlag() {
  return storage.secureGet<string>(GUEST_KEY, "");
}
export async function setGuestFlag() {
  return storage.secureSet(GUEST_KEY, "1");
}
export async function clearGuestFlag() {
  return storage.secureRemove(GUEST_KEY);
}

export function getBackendBaseUrl() {
  return BASE;
}

/** Error carrying the HTTP status and, when the backend sends an object detail, its machine code. */
export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

type Listener = () => void;
const passwordChangeListeners = new Set<Listener>();
/** Subscribe to "password_change_required" responses (403) from any API call. Returns an unsubscribe fn. */
export function onPasswordChangeRequired(fn: Listener) {
  passwordChangeListeners.add(fn);
  return () => { passwordChangeListeners.delete(fn); };
}

async function request(path: string, options: any = {}) {
  const token = await getToken();
  const headers: any = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const timeoutMs = typeof options.timeoutMs === "number" ? options.timeoutMs : DEFAULT_TIMEOUT_MS;
  const { timeoutMs: _t, ...fetchOpts } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetch(`${BASE}/api${path}`, {
      ...fetchOpts,
      headers,
      signal: controller.signal,
    });
    const text = await res.text();
    let data: any = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!res.ok) {
      const detail = (data && data.detail) || `Request failed (${res.status})`;
      let message: string;
      let code: string | undefined;
      if (typeof detail === "string") {
        message = detail;
      } else if (detail && typeof detail === "object" && typeof detail.message === "string") {
        message = detail.message;
        code = typeof detail.code === "string" ? detail.code : undefined;
      } else {
        message = JSON.stringify(detail);
      }
      if (res.status === 403 && code === "password_change_required") {
        passwordChangeListeners.forEach((fn) => { try { fn(); } catch {} });
      }
      throw new ApiError(message, res.status, code);
    }
    return data;
  } catch (err: any) {
    if (err?.name === "AbortError") {
      throw new Error(`Request timed out after ${timeoutMs}ms`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  get: (p: string, opts?: any) => request(p, opts),
  post: (p: string, body?: any, opts?: any) =>
    request(p, { ...opts, method: "POST", body: JSON.stringify(body || {}) }),
  put: (p: string, body?: any, opts?: any) =>
    request(p, { ...opts, method: "PUT", body: JSON.stringify(body || {}) }),
  del: (p: string, opts?: any) => request(p, { ...opts, method: "DELETE" }),
  patch: (p: string, body?: any, opts?: any) =>
    request(p, { ...opts, method: "PATCH", body: JSON.stringify(body || {}) }),
};
