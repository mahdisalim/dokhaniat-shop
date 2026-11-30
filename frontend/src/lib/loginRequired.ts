export const LOGIN_REASONS: Record<string, string> = {
  consult: 'لطفاً برای ثبت درخواست وارد حساب خود شوید.',
  ticket: 'لطفاً برای ثبت تیکت وارد حساب خود شوید.',
  checkout: 'برای تکمیل خرید و پرداخت باید وارد حساب شوید یا ثبت‌نام کنید.',
  wishlist: 'برای ذخیره علاقه‌مندی‌ها باید وارد حساب شوید یا ثبت‌نام کنید.',
  review: 'برای ثبت نظر باید وارد حساب شوید یا ثبت‌نام کنید.',
  quote: 'برای مشاهده یا تأیید پیش‌فاکتور باید وارد حساب شوید یا ثبت‌نام کنید.',
  account: 'برای ورود به حساب کاربری باید وارد شوید یا ثبت‌نام کنید.',
  notifications: 'برای مدیریت اعلان‌ها باید وارد حساب شوید یا ثبت‌نام کنید.',
  'order-tracking': 'برای پیگیری سفارش باید وارد حساب شوید یا ثبت‌نام کنید.',
  payment: 'برای پرداخت سفارش باید وارد حساب شوید یا ثبت‌نام کنید.',
};

const FALLBACK = 'برای ادامه باید وارد حساب شوید یا ثبت‌نام کنید.';

export function reasonText(reason: string | null | undefined): string {
  if (!reason) return FALLBACK;
  return LOGIN_REASONS[reason] || FALLBACK;
}

/** Notice to show on /login when a known reason is present; null for a plain visit. */
export function reasonNotice(reason: string | null | undefined): string | null {
  if (!reason) return null;
  return LOGIN_REASONS[reason] || null;
}

export function safeNext(raw: string | null | undefined, fallback = '/account'): string {
  if (!raw) return fallback;
  const s = raw.trim();
  if (!s.startsWith('/')) return fallback;
  if (s.startsWith('//') || s.startsWith('/\\')) return fallback;
  if (s.includes('://') || s.includes('\\')) return fallback;
  return s;
}

/** Send a guest to the login form, with a reason notice, then back to `next`. */
export function loginPath(next: string, reason: string): string {
  const n = safeNext(next, '/account');
  const params = new URLSearchParams();
  params.set('next', n);
  if (reason) params.set('reason', reason);
  return `/login?${params.toString()}`;
}

export const loginRequiredPath = loginPath;

type RedirectQuery = { next?: string | string[]; reason?: string | string[] };

export function legacyLoginPath(query: RedirectQuery, register = false): string {
  const next = Array.isArray(query.next) ? query.next[0] : query.next;
  const reason = Array.isArray(query.reason) ? query.reason[0] : query.reason;
  const path = loginPath(next || '/account', reason || (register ? '' : 'account'));
  return register ? `${path}&mode=register` : path;
}
