export const ORDER_STATUS_FA: Record<string, string> = {
  pending: 'ثبت‌شده',
  accepted: 'پذیرفته‌شده',
  rejected: 'ردشده',
  preparing: 'در حال تهیه',
  packing: 'بسته‌بندی',
  shipped: 'ارسال‌شده',
  delivered: 'تحویل‌شده',
  cancelled: 'لغوشده',
  // legacy keys still appear in older history rows
  pending_payment: 'ثبت‌شده',
  paid: 'ثبت‌شده',
  processing: 'در حال تهیه',
  completed: 'تحویل‌شده',
  refunded: 'لغوشده',
  failed: 'لغوشده',
};

export const ORDER_STATUSES = [
  'pending', 'accepted', 'rejected', 'preparing', 'packing', 'shipped', 'delivered', 'cancelled',
];

export const ORDER_STEPPER = ['pending', 'accepted', 'preparing', 'packing', 'shipped', 'delivered'] as const;

const LEGACY: Record<string, string> = {
  pending_payment: 'pending',
  paid: 'pending',
  processing: 'preparing',
  completed: 'delivered',
  refunded: 'cancelled',
  failed: 'cancelled',
};

export function normalizeOrderStatus(value?: string | null): string {
  const s = (value || '').trim() || 'pending';
  return LEGACY[s] || s;
}

export function statusFa(map: Record<string, string>, value?: string | null): string {
  if (!value) return '—';
  return map[value] || map[normalizeOrderStatus(value)] || value;
}

export const REVIEW_STATUS_FA: Record<string, string> = {
  pending: 'در انتظار تأیید',
  approved: 'تأییدشده',
  rejected: 'ردشده',
};

export const CONSULT_STATUS_FA: Record<string, string> = {
  new: 'جدید',
  in_progress: 'در حال پیگیری',
  done: 'انجام‌شده',
  cancelled: 'لغوشده',
};
