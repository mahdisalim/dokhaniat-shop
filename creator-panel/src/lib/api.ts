import { bk } from '@/lib/brand';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api';
const KEY = bk('creator_auth');

export type TokenBundle = {
  access_token: string;
  refresh_token: string;
  role: string;
  user_id: number;
  full_name: string;
};

export class ApiError extends Error {
  status: number;
  code?: string;
  detail?: unknown;
  constructor(
    message: string,
    status: number,
    code?: string,
    detail?: unknown,
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

function messageOf(d: unknown, fallback: string): string {
  if (typeof d === 'string' && d.trim()) return /[\u0600-\u06ff]/.test(d) ? d : fallback;
  if (Array.isArray(d) && d.length) {
    const f = d[0] as { msg?: string; message_fa?: string } | string;
    if (typeof f === 'string') return /[\u0600-\u06ff]/.test(f) ? f : fallback;
    return (f && (f.message_fa || (f.msg && /[\u0600-\u06ff]/.test(f.msg) ? f.msg : ''))) || fallback;
  }
  if (d && typeof d === 'object') {
    const o = d as { message_fa?: string; message?: string; detail?: string };
    return o.message_fa || (o.message && /[\u0600-\u06ff]/.test(o.message) ? o.message : '') || (o.detail && /[\u0600-\u06ff]/.test(o.detail) ? o.detail : '') || fallback;
  }
  return fallback;
}

export function getAuth(): TokenBundle | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as TokenBundle) : null;
  } catch {
    return null;
  }
}

export function saveAuth(t: TokenBundle) {
  window.localStorage.setItem(KEY, JSON.stringify(t));
}

export function clearAuth() {
  window.localStorage.removeItem(KEY);
}

let refreshing: Promise<boolean> | null = null;
async function refresh(): Promise<boolean> {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    const cur = getAuth();
    if (!cur?.refresh_token) return false;
    try {
      const r = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: cur.refresh_token }),
      });
      if (!r.ok) return false;
      const t = (await r.json()) as TokenBundle;
      saveAuth({ ...cur, ...t });
      return true;
    } catch {
      return false;
    } finally {
      setTimeout(() => {
        refreshing = null;
      }, 0);
    }
  })();
  return refreshing;
}

type Opts = RequestInit & { auth?: boolean };

export async function api<T = unknown>(
  path: string,
  opts: Opts = {},
  retried = false,
): Promise<T> {
  const { auth = true, headers, ...rest } = opts;
  const h: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(headers as Record<string, string> | undefined),
  };
  const tok = getAuth();
  if (auth && tok?.access_token) h.Authorization = `Bearer ${tok.access_token}`;
  const r = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: h,
    cache: 'no-store',
  });
  if (r.status === 401 && auth && !retried && (await refresh()))
    return api<T>(path, opts, true);
  const text = await r.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!r.ok) {
    const detail = data && typeof data === 'object' ? (data.detail ?? data) : data;
    const code = detail && typeof detail === 'object' ? detail.code : undefined;
    throw new ApiError(
      messageOf(
        detail,
        `خطایی رخ داد؛ دوباره تلاش کنید${code ? ` (کد ${code})` : ''}.`,
      ),
      r.status,
      code,
      detail,
    );
  }
  return data as T;
}
