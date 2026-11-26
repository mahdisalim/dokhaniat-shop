import { bk } from '@/lib/brand';
const KEY = bk('guest');

export function getGuestToken(): string | null {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem(KEY);
}

export function setGuestToken(token: string) {
  if (typeof window === 'undefined') return;
  localStorage.setItem(KEY, token);
  // cookie for SSR-less client reads (non-HttpOnly mirror; server uses header)
  document.cookie = `${KEY}=${encodeURIComponent(token)}; Path=/; Max-Age=${7 * 86400}; SameSite=Lax`;
}

export function guestHeaders(): Record<string, string> {
  const t = getGuestToken();
  return t ? { 'X-Guest-Token': t } : {};
}
