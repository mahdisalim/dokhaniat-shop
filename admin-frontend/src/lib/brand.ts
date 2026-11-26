/**
 * White-label branding. Everything brand-specific in the UI comes from here, and every value
 * can be overridden at build time with NEXT_PUBLIC_* env vars (see .env.example), so the same
 * marketplace can be re-skinned for another vertical without code changes.
 */
const env = (k: string | undefined, d: string) => (k && k.trim() ? k.trim() : d);

export const BRAND = {
  /** Display name (Persian). */
  name: env(process.env.NEXT_PUBLIC_BRAND_NAME, 'دخانیات'),
  /** Short tagline under the name / in <title>. */
  tagline: env(process.env.NEXT_PUBLIC_BRAND_TAGLINE, 'بازارچهٔ چندفروشندهٔ دخانیات'),
  /** Theme id, matches html[data-brand-theme] blocks in styles/themes/*.css. */
  theme: env(process.env.NEXT_PUBLIC_BRAND_THEME, 'tobacco-lounge'),
  /** Prefix for localStorage keys and window events (keeps two brands on one domain apart). */
  key: env(process.env.NEXT_PUBLIC_BRAND_KEY, 'mkt'),
  /** Public storefront URL (admin uses it for "open on site" links). */
  shopUrl: env(process.env.NEXT_PUBLIC_SHOP_URL, 'http://shop.local').replace(/\/$/, ''),
  logo: env(process.env.NEXT_PUBLIC_BRAND_LOGO, '/images/logo.png?v=2'),
  locale: env(process.env.NEXT_PUBLIC_LOCALE, 'fa_IR'),
} as const;

/** Namespaced localStorage key / event name: bk('auth') -> 'mkt_auth'. */
export const bk = (name: string) => `${BRAND.key}_${name}`;
export const bev = (name: string) => `${BRAND.key}-${name}`;

/** Browser UI colour (address bar / PWA) per theme; follows NEXT_PUBLIC_BRAND_THEME. */
const THEME_COLORS: Record<string, string> = { 'tobacco-lounge': '#3d2817' };
export const THEME_COLOR = env(process.env.NEXT_PUBLIC_BRAND_THEME_COLOR, THEME_COLORS[BRAND.theme] || '#ffffff');
