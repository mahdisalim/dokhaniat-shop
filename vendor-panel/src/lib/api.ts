import { bk } from '@/lib/brand';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api';
const KEY = bk('vendor_auth');

export type TokenBundle = { access_token: string; refresh_token: string; role: string; user_id: number; full_name: string };

export class ApiError extends Error {
  status: number;
  code?: string;
  detail?: unknown;
  constructor(message: string, status: number, code?: string, detail?: unknown) {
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
    const detail = data && typeof data === 'object' ? (data.detail ?? data) : data;
    const code = detail && typeof detail === 'object' ? detail.code : undefined;
    throw new ApiError(messageOf(detail, `خطایی رخ داد؛ دوباره تلاش کنید${code ? ` (کد ${code})` : ''}.`), r.status, code, detail);
  }
  return data as T;
}

export const vapi = <T = unknown>(path: string, opts: Opts = {}) => api<T>(`/vendor${path}`, opts);

/** Multipart upload to the vendor service (browser sets the boundary; same auth + refresh as api()). */
export async function vupload<T = unknown>(path: string, fd: FormData, retried = false): Promise<T> {
  const tok = getAuth();
  const r = await fetch(`${API_BASE}/vendor${path}`, {
    method: 'POST', body: fd, cache: 'no-store',
    headers: tok?.access_token ? { Authorization: `Bearer ${tok.access_token}` } : {},
  });
  if (r.status === 401 && !retried && (await refresh())) return vupload<T>(path, fd, true);
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!r.ok) {
    const detail = data && typeof data === 'object' ? (data.detail ?? data) : data;
    const code = detail && typeof detail === 'object' ? detail.code : undefined;
    const fallback = r.status === 413 ? 'حجم فایل بیش از حد مجاز است' : `خطایی رخ داد؛ دوباره تلاش کنید${code ? ` (کد ${code})` : ''}.`;
    throw new ApiError(messageOf(detail, fallback), r.status, code, detail);
  }
  return data as T;
}

export const apiUrl = (path: string) => `${API_BASE}${path}`;

/** Private file (document) as an object URL: documents are never public, so fetch with the token. */
export async function vblobUrl(apiPath: string, retried = false): Promise<string> {
  const tok = getAuth();
  const r = await fetch(`${API_BASE}${apiPath}`, { cache: 'no-store', headers: tok?.access_token ? { Authorization: `Bearer ${tok.access_token}` } : {} });
  if (r.status === 401 && !retried && (await refresh())) return vblobUrl(apiPath, true);
  if (!r.ok) throw new ApiError('دریافت فایل ناموفق بود', r.status);
  return URL.createObjectURL(await r.blob());
}

export const toman = (n: number | null | undefined) => `${Number(n || 0).toLocaleString('fa-IR')} تومان`;
export const faNum = (n: number | null | undefined) => Number(n || 0).toLocaleString('fa-IR');

export type Profile = {
  id: number; user_id: number; shop_name_fa: string; slug: string; contact_name: string; phone: string; email: string;
  city: string; address: string; description_fa: string; sales_mode: string; wholesale_enabled?: boolean; delivery_modes: string[];
  pickup_address: string; status: VendorStatus; status_fa: string;
  catalog_vendor_id: number | null; admin_note?: string; logo_url?: string | null;
  selling_blocked_reason?: string; can_sell?: boolean; review_round?: number; submitted_at?: string | null;
};
export type VendorStatus = 'draft' | 'submitted' | 'needs_changes' | 'approved' | 'rejected' | 'suspended';

/** Modes a vendor can offer (platform_warehouse belongs to the store itself). */
export const MODE_FA: Record<string, string> = {
  vendor_direct: 'ارسال توسط خودم',
  in_person_pickup: 'تحویل حضوری',
  platform_fulfilment: 'ارسال یکجا توسط فروشگاه',
};
export const ALL_MODE_FA: Record<string, string> = {
  ...MODE_FA, platform_warehouse: 'ارسال از انبار فروشگاه', vendor_shipping: 'ارسال توسط خودم', platform_shipping: 'ارسال توسط فروشگاه',
};
export const STATUS_FA: Record<VendorStatus, string> = {
  draft: 'در حال تکمیل', submitted: 'در انتظار بررسی', needs_changes: 'نیاز به اصلاح',
  approved: 'تأیید شده', rejected: 'رد شده', suspended: 'تعلیق شده',
};
export const SALES_FA: Record<string, string> = { retail_only: 'فقط خرده‌فروشی', wholesale_only: 'فقط عمده‌فروشی', both: 'خرده و عمده' };
