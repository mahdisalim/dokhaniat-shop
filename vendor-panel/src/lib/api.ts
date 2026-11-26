import { bk } from '@/lib/brand';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api';
const KEY = bk('vendor_auth');

export type TokenBundle = { access_token: string; refresh_token: string; role: string; user_id: number; full_name: string };

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function messageOf(d: unknown, fallback: string): string {
  if (typeof d === 'string' && d.trim()) return d;
  if (Array.isArray(d) && d.length) {
    const f = d[0] as { msg?: string; message_fa?: string };
    return (f && (f.message_fa || f.msg)) || fallback;
  }
  if (d && typeof d === 'object') {
    const o = d as { message_fa?: string; message?: string };
    return o.message_fa || o.message || fallback;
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
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: cur.refresh_token }),
      });
      if (!r.ok) return false;
      const t = (await r.json()) as TokenBundle;
      saveAuth({ ...cur, ...t });
      return true;
    } catch {
      return false;
    } finally {
      setTimeout(() => { refreshing = null; }, 0);
    }
  })();
  return refreshing;
}

type Opts = RequestInit & { auth?: boolean };

export async function api<T = unknown>(path: string, opts: Opts = {}, retried = false): Promise<T> {
  const { auth = true, headers, ...rest } = opts;
  const h: Record<string, string> = { 'Content-Type': 'application/json', ...(headers as Record<string, string> | undefined) };
  const tok = getAuth();
  if (auth && tok?.access_token) h.Authorization = `Bearer ${tok.access_token}`;
  const r = await fetch(`${API_BASE}${path}`, { ...rest, headers: h, cache: 'no-store' });
  if (r.status === 401 && auth && !retried && (await refresh())) return api<T>(path, opts, true);
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!r.ok) {
    const detail = data && typeof data === 'object' ? data.detail : data;
    const code = detail && typeof detail === 'object' ? detail.code : undefined;
    throw new ApiError(messageOf(detail, r.status >= 500 ? 'خطای سرور؛ کمی بعد دوباره تلاش کنید' : 'درخواست ناموفق بود'), r.status, code);
  }
  return data as T;
}

export const vapi = <T = unknown>(path: string, opts: Opts = {}) => api<T>(`/vendor${path}`, opts);

export const toman = (n: number | null | undefined) => `${Number(n || 0).toLocaleString('fa-IR')} تومان`;
export const faNum = (n: number | null | undefined) => Number(n || 0).toLocaleString('fa-IR');

export type Profile = {
  id: number; user_id: number; shop_name_fa: string; slug: string; contact_name: string; phone: string; email: string;
  city: string; address: string; description_fa: string; sales_mode: string; delivery_modes: string[];
  pickup_address: string; status: 'pending' | 'approved' | 'suspended' | 'rejected'; status_fa: string;
  catalog_vendor_id: number | null; admin_note?: string;
};

export const MODE_FA: Record<string, string> = {
  platform_shipping: 'ارسال توسط فروشگاه مرکزی',
  vendor_shipping: 'ارسال توسط فروشنده',
  in_person_pickup: 'تحویل حضوری',
};
export const SALES_FA: Record<string, string> = { retail_only: 'فقط خرده‌فروشی', wholesale_only: 'فقط عمده‌فروشی', both: 'خرده و عمده' };
