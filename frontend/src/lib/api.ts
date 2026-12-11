import { bk, bev } from '@/lib/brand';
const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api';

export type TokenBundle = {
  access_token: string;
  refresh_token: string;
  role: string;
  user_id: number;
  full_name: string;
};

export type Me = {
  id: number;
  email: string | null;
  phone: string | null;
  full_name: string;
  role: string;
  is_active: boolean;
  email_verified: boolean;
  phone_verified: boolean;
  has_password: boolean;
};

export class ApiError extends Error {
  status: number;
  code?: string;
  channel?: string;
  fields?: Record<string, string>;
  retryAfter?: number;
  constructor(message: string, status: number, code?: string, channel?: string, fields?: Record<string, string>, retryAfter?: number) {
    super(message);
    this.retryAfter = retryAfter;
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.channel = channel;
    this.fields = fields;
  }
}

export const SESSION_EXPIRED_FA = 'نشست شما منقضی شده است. لطفاً دوباره وارد شوید.';

function genericErrorMessage(code?: string): string {
  return `خطایی رخ داد؛ دوباره تلاش کنید${code ? ` (کد ${code})` : ''}.`;
}

function messageFromDetail(d: unknown, fallback: string): string {
  if (typeof d === 'string' && d.trim()) return /[\u0600-\u06ff]/.test(d) ? d : fallback;
  if (Array.isArray(d) && d.length) {
    const first = d[0] as { msg?: string; message_fa?: string; message?: string } | string;
    if (typeof first === 'string' && first.trim()) return /[\u0600-\u06ff]/.test(first) ? first : fallback;
    if (first && typeof first === 'object') {
      return first.message_fa || (first.msg && /[\u0600-\u06ff]/.test(first.msg) ? first.msg : '') || (first.message && /[\u0600-\u06ff]/.test(first.message) ? first.message : '') || fallback;
    }
  }
  if (d && typeof d === 'object') {
    const o = d as { message_fa?: string; message?: string; detail?: string };
    if (typeof o.message_fa === 'string' && o.message_fa.trim()) return o.message_fa;
    if (typeof o.message === 'string' && o.message.trim() && /[\u0600-\u06ff]/.test(o.message)) return o.message;
    if (typeof o.detail === 'string' && o.detail.trim() && /[\u0600-\u06ff]/.test(o.detail)) return o.detail;
  }
  return fallback;
}

/** Read JWT exp without verifying the signature. Unreadable tokens are treated as expired. */
function jwtExp(token: string): number | null {
  try {
    const part = token.split('.')[1];
    if (!part) return null;
    const b64 = part.replace(/-/g, '+').replace(/_/g, '/');
    const pad = '='.repeat((4 - (b64.length % 4)) % 4);
    const json = JSON.parse(atob(b64 + pad));
    return typeof json.exp === 'number' ? json.exp : null;
  } catch {
    return null;
  }
}

function jwtExpired(token: string | null | undefined, skewSec = 0): boolean {
  if (!token || typeof token !== 'string') return true;
  const exp = jwtExp(token);
  if (exp == null) return true;
  return exp <= Date.now() / 1000 + skewSec;
}

/** True if the access token is still valid, or a refresh token can still be used. No side effects (safe in getSnapshot). */
function bundleStillUsable(b: TokenBundle): boolean {
  return !jwtExpired(b.access_token, 0) || !jwtExpired(b.refresh_token, 0);
}

const TOKEN_KEY = bk('auth');
const AUTH_EVENT = bev('auth');
const AUTH_CHANNEL = bev('auth');
const ME_MAX_AGE_MS = 3 * 60 * 1000;

// useSyncExternalStore requires getSnapshot to return a cached reference
// when the underlying data has not changed. JSON.parse() every call would
// throw "The result of getSnapshot should be cached to avoid an infinite loop"
// for any logged-in visitor (this is what crashed the storefront home page).
let authRaw: string | null = null;
let authCached: TokenBundle | null = null;
let authInited = false;

function readAuthSnapshot(): TokenBundle | null {
  if (typeof window === 'undefined') return null;
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(TOKEN_KEY);
  } catch {
    authInited = true;
    authRaw = null;
    authCached = null;
    return null;
  }
  if (authInited && raw === authRaw) return authCached;
  authInited = true;
  authRaw = raw;
  if (!raw) {
    authCached = null;
    return null;
  }
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || typeof (parsed as TokenBundle).access_token !== 'string' || !(parsed as TokenBundle).access_token) {
      // Legacy / malformed bundles must not crash the tree; treat as signed out.
      authCached = null;
      return null;
    }
    const bundle = parsed as TokenBundle;
    if (typeof bundle.full_name !== 'string') bundle.full_name = bundle.full_name == null ? '' : String(bundle.full_name);
    if (typeof bundle.role !== 'string') bundle.role = 'customer';
    // Expired access + expired/missing refresh: hide immediately so the header
    // does not look signed-in. Do not write localStorage here (getSnapshot must be pure).
    if (!bundleStillUsable(bundle)) {
      authCached = null;
      return null;
    }
    authCached = bundle;
    return authCached;
  } catch {
    authCached = null;
    return null;
  }
}

export function loadAuth(): TokenBundle | null {
  return readAuthSnapshot();
}

export function saveAuth(t: TokenBundle | null) {
  if (typeof window === 'undefined') return;
  try {
    if (!t) localStorage.removeItem(TOKEN_KEY);
    else localStorage.setItem(TOKEN_KEY, JSON.stringify(t));
  } catch {
    /* private mode / quota */
  }
  authInited = false;
  authRaw = null;
  authCached = null;
  readAuthSnapshot();
  notifyAuth();
}

function clearAuthIfPresent() {
  // Always drop leftover storage, even if the snapshot already hid an expired bundle.
  if (typeof window === 'undefined') return;
  let had = false;
  try { had = !!localStorage.getItem(TOKEN_KEY); } catch { /* ignore */ }
  if (had || authCached) saveAuth(null);
}

function notifyAuth() {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event(AUTH_EVENT));
  try {
    const bc = new BroadcastChannel(AUTH_CHANNEL);
    bc.postMessage({ type: 'auth-changed' });
    bc.close();
  } catch {
    /* BroadcastChannel may be unavailable */
  }
}

/** Subscribe to auth changes in this tab and other tabs. */
export function subscribeAuth(onChange: () => void) {
  if (typeof window === 'undefined') return () => {};
  const onStorage = (e: StorageEvent) => {
    if (e.key === null || e.key === TOKEN_KEY) onChange();
  };
  window.addEventListener('storage', onStorage);
  window.addEventListener(AUTH_EVENT, onChange);
  let bc: BroadcastChannel | null = null;
  try {
    bc = new BroadcastChannel(AUTH_CHANNEL);
    bc.onmessage = () => onChange();
  } catch {
    bc = null;
  }
  return () => {
    window.removeEventListener('storage', onStorage);
    window.removeEventListener(AUTH_EVENT, onChange);
    bc?.close();
  };
}

let refreshInFlight: Promise<TokenBundle | null> | null = null;

/** Exchange the stored refresh token for a new bundle. Dedupes concurrent calls. */
export async function refreshSession(): Promise<TokenBundle | null> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    const current = loadAuth();
    const rt = current?.refresh_token;
    if (!rt || typeof rt !== 'string' || jwtExpired(rt, 0)) {
      clearAuthIfPresent();
      return null;
    }
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: rt }),
      });
      if (!res.ok) {
        if (res.status === 401 || res.status === 403) {
          // Refresh tokens are single-use: another tab may already have rotated it — adopt that one.
          let latest: TokenBundle | null = null;
          try { latest = JSON.parse(localStorage.getItem(TOKEN_KEY) || 'null'); } catch { latest = null; }
          if (latest && latest.refresh_token && latest.refresh_token !== rt && !jwtExpired(latest.access_token, 0)) {
            saveAuth(latest);
            return latest;
          }
          clearAuthIfPresent();
        }
        return null;
      }
      const tokens = (await res.json()) as Partial<TokenBundle>;
      if (!tokens?.access_token || typeof tokens.access_token !== 'string') return null;
      const prev = loadAuth();
      const next: TokenBundle = {
        access_token: tokens.access_token,
        refresh_token: typeof tokens.refresh_token === 'string' && tokens.refresh_token ? tokens.refresh_token : rt,
        role: typeof tokens.role === 'string' && tokens.role ? tokens.role : (prev?.role || 'customer'),
        user_id: typeof tokens.user_id === 'number' ? tokens.user_id : (prev?.user_id ?? 0),
        full_name: typeof tokens.full_name === 'string' ? tokens.full_name : (prev?.full_name || ''),
      };
      saveAuth(next);
      return next;
    } catch {
      return null; // network error: keep the existing session
    }
  })();
  try {
    return await refreshInFlight;
  } finally {
    refreshInFlight = null;
  }
}

/** Return a valid access token, refreshing proactively if the current one is expired or close to it. */
export async function ensureAccessToken(): Promise<string | null> {
  const auth = loadAuth();
  if (auth?.access_token && !jwtExpired(auth.access_token, 30)) return auth.access_token;
  if (auth?.refresh_token && !jwtExpired(auth.refresh_token, 0)) {
    const fresh = await refreshSession();
    if (fresh?.access_token) return fresh.access_token;
  }
  clearAuthIfPresent();
  return null;
}

let lastMeAt = 0;
let sessionValidateInFlight: Promise<TokenBundle | null> | null = null;

/**
 * Validate the stored session: JWT exp immediately, refresh once if needed,
 * then GET /auth/me at most every few minutes. Clears auth (and broadcasts)
 * when the session is dead. Safe to call on load, focus, and visibility.
 */
export async function validateSession(opts?: { forceMe?: boolean }): Promise<TokenBundle | null> {
  if (sessionValidateInFlight && !opts?.forceMe) return sessionValidateInFlight;
  const run = (async () => {
    const token = await ensureAccessToken();
    if (!token) {
      lastMeAt = 0;
      return null;
    }
    const needMe = !!opts?.forceMe || !lastMeAt || (Date.now() - lastMeAt > ME_MAX_AGE_MS);
    if (!needMe) return loadAuth();
    try {
      const res = await fetch(`${API_BASE}/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
      if (res.ok) {
        lastMeAt = Date.now();
        return loadAuth();
      }
      if (res.status === 401 || res.status === 403) {
        const fresh = await refreshSession();
        if (fresh?.access_token) {
          const retry = await fetch(`${API_BASE}/auth/me`, { headers: { Authorization: `Bearer ${fresh.access_token}` } });
          if (retry.ok) {
            lastMeAt = Date.now();
            return loadAuth();
          }
        }
        clearAuthIfPresent();
        lastMeAt = 0;
        return null;
      }
      return loadAuth();
    } catch {
      return loadAuth();
    }
  })();
  sessionValidateInFlight = run;
  try {
    return await run;
  } finally {
    if (sessionValidateInFlight === run) sessionValidateInFlight = null;
  }
}

type ApiOpts = RequestInit & { auth?: boolean; _retry?: boolean };

export async function api<T = unknown>(
  path: string,
  opts: ApiOpts = {},
): Promise<T> {
  const { auth: useAuthHeader = true, _retry = false, ...rest } = opts;
  const headers = new Headers(rest.headers || {});
  if (!headers.has('Content-Type') && rest.body && !(typeof FormData !== 'undefined' && rest.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  if (useAuthHeader) {
    const token = _retry ? (loadAuth()?.access_token || null) : await ensureAccessToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, { ...rest, headers });
  if (res.status === 401 && useAuthHeader && !_retry && path !== '/auth/refresh') {
    const fresh = await refreshSession();
    if (fresh?.access_token) {
      return api<T>(path, { ...opts, _retry: true });
    }
    clearAuthIfPresent();
  }
  if (!res.ok) {
    let message = res.status === 401 && useAuthHeader ? SESSION_EXPIRED_FA : genericErrorMessage();
    let code: string | undefined;
    let channel: string | undefined;
    let fields: Record<string, string> | undefined;
    let retryAfter: number | undefined;
    try {
      const j = await res.json();
      const d = j.detail ?? j;
      if (d && typeof d === 'object' && !Array.isArray(d)) {
        const o = d as { code?: string; channel?: string; fields?: Record<string, string>; retry_after?: number };
        code = o.code;
        if (typeof o.retry_after === 'number') retryAfter = o.retry_after;
        channel = o.channel;
        if (o.fields && typeof o.fields === 'object') fields = o.fields;
      }
      message = messageFromDetail(d, res.status === 401 && useAuthHeader ? SESSION_EXPIRED_FA : genericErrorMessage(code));
      if (res.status === 401 && useAuthHeader) {
        if (code === 'login_required' && typeof (d as { message_fa?: string })?.message_fa === 'string') {
          /* keep the server's Persian message */
        } else if (/invalid token|not authenticated|unauthorized/i.test(message)) {
          message = SESSION_EXPIRED_FA;
        }
      }
    } catch { /* ignore */ }
    throw new ApiError(typeof message === 'string' ? message : JSON.stringify(message), res.status, code, channel, fields, retryAfter);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** Authenticated fetch that refreshes the access token when needed (for non-JSON responses like invoices). */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const run = async (token: string | null) => {
    const headers = new Headers(init.headers || {});
    if (token) headers.set('Authorization', `Bearer ${token}`);
    return fetch(`${API_BASE}${path}`, { ...init, headers });
  };
  let res = await run(await ensureAccessToken());
  if (res.status === 401) {
    const fresh = await refreshSession();
    if (fresh?.access_token) res = await run(fresh.access_token);
    else clearAuthIfPresent();
  }
  return res;
}

/** Revoke this device's refresh token on the server (#10); never blocks sign-out. */
export function revokeServerSession(): void {
  if (typeof window === 'undefined') return;
  const t = loadAuth();
  if (!t?.refresh_token) return;
  try {
    fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: t.refresh_token }),
      keepalive: true,
    }).catch(() => {});
  } catch { /* ignore */ }
}
