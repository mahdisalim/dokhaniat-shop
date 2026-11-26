import { bk, bev } from '@/lib/brand';
import { authFetch, saveAuth, revokeServerSession, SESSION_EXPIRED_FA } from '@/lib/api';

export const ORDER_STATUS_FA: Record<string, string> = {
  pending: 'ثبت‌شده',
  accepted: 'پذیرفته‌شده',
  rejected: 'ردشده',
  preparing: 'در حال تهیه',
  packing: 'بسته‌بندی',
  shipped: 'ارسال‌شده',
  delivered: 'تحویل‌شده',
  cancelled: 'لغوشده',
  pending_payment: 'ثبت‌شده',
  paid: 'ثبت‌شده',
  processing: 'در حال تهیه',
  completed: 'تحویل‌شده',
  refunded: 'لغوشده',
  failed: 'لغوشده',
};

export const ORDER_STEPPER = ['pending', 'accepted', 'preparing', 'packing', 'shipped', 'delivered'] as const;

const LEGACY_ORDER: Record<string, string> = {
  pending_payment: 'pending',
  paid: 'pending',
  processing: 'preparing',
  completed: 'delivered',
  refunded: 'cancelled',
  failed: 'cancelled',
};

export function normalizeOrderStatus(value?: string | null): string {
  const s = (value || '').trim() || 'pending';
  return LEGACY_ORDER[s] || s;
}

export const CONSULT_STATUS_FA: Record<string, string> = {
  new: 'جدید',
  in_progress: 'در حال پیگیری',
  done: 'انجام‌شده',
  cancelled: 'لغوشده',
};

export const REVIEW_STATUS_FA: Record<string, string> = {
  pending: 'در انتظار تأیید',
  approved: 'منتشرشده',
  rejected: 'ردشده',
};

export function statusLabel(map: Record<string, string>, value: string | null | undefined): string {
  if (!value) return '—';
  return map[value] || map[normalizeOrderStatus(value)] || value;
}

export function orderStatusTone(status: string): 'ok' | 'accent' | 'trust' | 'muted' | 'danger' {
  const s = normalizeOrderStatus(status);
  if (s === 'delivered') return 'ok';
  if (s === 'pending') return 'accent';
  if (s === 'rejected' || s === 'cancelled') return 'danger';
  return 'trust';
}

export function shortName(full?: string | null): string {
  const parts = (full || '').trim().split(/\s+/).filter(Boolean);
  return parts[0] || 'حساب';
}

export function initials(full?: string | null): string {
  const parts = (full || '').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return 'ح';
  if (parts.length === 1) return parts[0].slice(0, 1);
  return (parts[0].slice(0, 1) + parts[1].slice(0, 1));
}

export function logoutNow() {
  revokeServerSession();
  saveAuth(null);
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(bev('auth')));
    window.dispatchEvent(new Event(bev('cart')));
    window.dispatchEvent(new Event(bev('wishlist')));
  }
}

export type RecentView = { id: number; ts?: number };

export function listRecentViews(): RecentView[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = localStorage.getItem(bk('recent_views')) || localStorage.getItem(bk('recent')) || '[]';
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    if (parsed[0] && typeof parsed[0] === 'object') {
      return parsed.filter((x: RecentView) => x && typeof x.id === 'number');
    }
    return parsed.filter((x: unknown) => typeof x === 'number').map((id: number) => ({ id }));
  } catch {
    return [];
  }
}

export async function openInvoice(orderId: number) {
  const res = await authFetch(`/orders/orders/${orderId}/invoice.html`);
  if (!res.ok) throw new Error(res.status === 401 ? SESSION_EXPIRED_FA : 'فاکتور در دسترس نیست');
  const html = await res.text();
  const url = URL.createObjectURL(new Blob([html], { type: 'text/html; charset=utf-8' }));
  window.open(url, '_blank', 'noopener');
}
