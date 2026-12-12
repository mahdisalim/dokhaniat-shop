import { bk } from '@/lib/brand';
const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api';

export type TokenBundle = {
  access_token: string;
  refresh_token: string;
  role: string;
  user_id: number;
  full_name: string;
};

const TOKEN_KEY = bk('auth');
export const SESSION_EXPIRED_FA = 'نشست شما منقضی شده است. لطفاً دوباره وارد شوید.';

/** Read JWT exp without verifying the signature. Unreadable tokens count as expired. */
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

export function loadAuth(): TokenBundle | null {
  if (typeof window === 'undefined') return null;
  let raw: string | null = null;
  try { raw = localStorage.getItem(TOKEN_KEY); } catch { return null; }
  if (!raw) return null;
  try {
    const b = JSON.parse(raw) as TokenBundle;
    if (!b || typeof b.access_token !== 'string' || !b.access_token) return null;
    // Both tokens dead: treat as signed out.
    if (jwtExpired(b.access_token) && jwtExpired(b.refresh_token)) return null;
    return b;
  } catch {
    return null;
  }
}

export function saveAuth(t: TokenBundle | null) {
  if (typeof window === 'undefined') return;
  try {
    if (!t) localStorage.removeItem(TOKEN_KEY);
    else localStorage.setItem(TOKEN_KEY, JSON.stringify(t));
  } catch { /* ignore */ }
}

/** Sign out and send the admin to /login?next=<current page>. */
export function signOutToLogin() {
  saveAuth(null);
  if (typeof window === 'undefined') return;
  const here = window.location.pathname + window.location.search;
  if (window.location.pathname.startsWith('/login')) return;
  window.location.assign(`/login?next=${encodeURIComponent(here)}&expired=1`);
}

let refreshInFlight: Promise<TokenBundle | null> | null = null;

function storedBundle(): TokenBundle | null {
  try { return JSON.parse(localStorage.getItem(TOKEN_KEY) || 'null'); } catch { return null; }
}

/** Exchange the refresh token once (deduped across concurrent calls). */
export async function refreshSession(): Promise<TokenBundle | null> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    let current: TokenBundle | null = null;
    try { current = JSON.parse(localStorage.getItem(TOKEN_KEY) || 'null'); } catch { current = null; }
    const rt = current?.refresh_token;
    if (!rt || jwtExpired(rt)) return null;
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: rt }),
      });
      if (!res.ok) {
        // Refresh tokens are single-use: another tab may already have rotated it — adopt that one.
        const latest = storedBundle();
        if (latest && latest.refresh_token !== rt && !jwtExpired(latest.access_token, 0)) return latest;
        return null;
      }
      const tok = (await res.json()) as Partial<TokenBundle>;
      if (!tok?.access_token) return null;
      const next: TokenBundle = {
        access_token: tok.access_token,
        refresh_token: tok.refresh_token || rt,
        role: tok.role || current?.role || 'customer',
        user_id: typeof tok.user_id === 'number' ? tok.user_id : (current?.user_id ?? 0),
        full_name: typeof tok.full_name === 'string' ? tok.full_name : (current?.full_name || ''),
      };
      saveAuth(next);
      return next;
    } catch {
      return null;
    }
  })();
  try { return await refreshInFlight; } finally { refreshInFlight = null; }
}

/** A valid access token, refreshed proactively if expired or about to expire. */
export async function ensureAccessToken(): Promise<string | null> {
  const a = loadAuth();
  if (!a) return null;
  if (!jwtExpired(a.access_token, 30)) return a.access_token;
  const fresh = await refreshSession();
  return fresh?.access_token || null;
}

/**
 * fetch() with the admin bearer token. Refreshes before expiry, retries once
 * after a 401, then signs out to /login?next=… so nothing fails silently.
 */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const url = path.startsWith('/api/') ? path : `${API_BASE}${path}`;
  const run = (token: string | null) => {
    const headers = new Headers(init.headers || {});
    if (token) headers.set('Authorization', `Bearer ${token}`);
    return fetch(url, { ...init, headers });
  };
  const hadSession = !!loadAuth();
  let res = await run(await ensureAccessToken());
  if (res.status === 401 && hadSession) {
    const fresh = await refreshSession();
    if (fresh?.access_token) res = await run(fresh.access_token);
    if (res.status === 401) signOutToLogin();
  }
  return res;
}

async function errorMessage(res: Response): Promise<string> {
  let detail = res.status === 401 ? SESSION_EXPIRED_FA : 'خطایی رخ داد؛ دوباره تلاش کنید.';
  try {
    const j = await res.json();
    const d = j?.detail ?? j;
    const code = d && typeof d === 'object' ? d.code : j?.code;
    const fallback = `خطایی رخ داد؛ دوباره تلاش کنید${code ? ` (کد ${code})` : ''}.`;
    if (typeof d === 'string') detail = /[\u0600-\u06ff]/.test(d) ? d : fallback;
    else if (Array.isArray(d) && d.length) detail = d[0]?.message_fa || (/[\u0600-\u06ff]/.test(d[0]?.msg || '') ? d[0].msg : fallback);
    else if (d && typeof d === 'object') detail = d.message_fa || (/[\u0600-\u06ff]/.test(d.message || '') ? d.message : fallback);
    else if (d) detail = /[\u0600-\u06ff]/.test(String(d)) ? String(d) : fallback;
  } catch { /* ignore */ }
  if (res.status === 401 && /invalid token|not authenticated|unauthorized/i.test(detail)) detail = SESSION_EXPIRED_FA;
  return detail;
}

export async function api<T = unknown>(
  path: string,
  opts: RequestInit & { auth?: boolean } = {},
): Promise<T> {
  const { auth: useAuth = true, ...rest } = opts;
  const headers = new Headers(rest.headers || {});
  if (!headers.has('Content-Type') && rest.body && !(rest.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  const res = useAuth
    ? await authFetch(path, { ...rest, headers })
    : await fetch(`${API_BASE}${path}`, { ...rest, headers });
  if (!res.ok) throw new Error(await errorMessage(res));
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** Multipart upload (no JSON content-type) with the same auth handling as api(). */
export async function apiUpload<T = unknown>(path: string, file: File, field = 'file'): Promise<T> {
  const fd = new FormData();
  fd.append(field, file);
  return apiUploadForm<T>(path, fd);
}

export async function apiUploadForm<T = unknown>(path: string, fd: FormData): Promise<T> {
  const res = await authFetch(path, { method: 'POST', body: fd });
  if (!res.ok) throw new Error(await errorMessage(res));
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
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
