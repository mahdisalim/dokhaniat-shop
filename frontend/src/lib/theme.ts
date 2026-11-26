import { bk, bev } from '@/lib/brand';

export type Theme = 'light' | 'dark';

export function currentTheme(): Theme {
  if (typeof document === 'undefined') return 'light';
  return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
}

/** Apply + persist the colour theme and tell every toggle (header, mobile menu) to re-sync. */
export function applyTheme(next: Theme) {
  document.documentElement.setAttribute('data-theme', next);
  try { localStorage.setItem(bk('theme'), next); } catch {}
  window.dispatchEvent(new CustomEvent(bev('theme'), { detail: next }));
}
