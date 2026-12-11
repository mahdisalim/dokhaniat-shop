import { authFetch } from '@/lib/api';

export type Page<T> = { items: T[]; total: number | null; next: string | null };

/** GET a list endpoint that pages via X-Total-Count / X-Next-Cursor headers (#36). */
export async function apiPage<T>(path: string): Promise<Page<T>> {
  const res = await authFetch(path);
  if (!res.ok) {
    let msg = 'خطایی رخ داد؛ دوباره تلاش کنید.';
    try {
      const j = await res.json();
      const detail = j?.detail ?? j;
      const code = detail && typeof detail === 'object' ? detail.code : j?.code;
      const fallback = `خطایی رخ داد؛ دوباره تلاش کنید${code ? ` (کد ${code})` : ''}.`;
      if (typeof detail === 'string' && /[\u0600-\u06ff]/.test(detail)) msg = detail;
      else if (detail && typeof detail === 'object') msg = detail.message_fa || (/[\u0600-\u06ff]/.test(detail.message || '') ? detail.message : fallback);
      else msg = fallback;
    } catch { /* keep the Persian fallback */ }
    throw new Error(msg);
  }
  const items = (await res.json()) as T[];
  const total = res.headers.get('X-Total-Count');
  return { items, total: total != null ? Number(total) : null, next: res.headers.get('X-Next-Cursor') };
}

/** Download a CSV export with the admin token (#37). */
export async function downloadCsv(path: string, filename: string): Promise<void> {
  const res = await authFetch(path);
  if (!res.ok) throw new Error(res.status === 403 ? 'دسترسی ندارید' : 'دریافت خروجی ناموفق بود');
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Build a query string, skipping empty values. */
export function qs(params: Record<string, string | number | null | undefined>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && String(v) !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}

export function todayStamp(): string {
  const d = new Date();
  return `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
}
