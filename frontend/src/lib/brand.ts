/**
 * White-label branding. Everything brand-specific in the UI comes from here, and every value
 * can be overridden at build time with NEXT_PUBLIC_* env vars (see .env.example), so the same
 * marketplace can be re-skinned for another vertical without code changes.
 */
import { resolveBrandDefaults } from './brand-defaults.mjs';

const env = (k: string | undefined, d: string) => (k && k.trim() ? k.trim() : d);

const resolvedBrand = resolveBrandDefaults({
  name: process.env.NEXT_PUBLIC_BRAND_NAME,
  tagline: process.env.NEXT_PUBLIC_BRAND_TAGLINE,
  theme: process.env.NEXT_PUBLIC_BRAND_THEME,
});

export const BRAND = {
  /** Display name (Persian). */
  name: resolvedBrand.name,
  /** Short tagline under the name / in <title>. */
  tagline: resolvedBrand.tagline,
  /** Theme id, matches html[data-brand-theme] blocks in styles/themes/*.css. */
  theme: resolvedBrand.theme,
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
