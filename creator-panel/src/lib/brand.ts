/** White-label: every brand value is a NEXT_PUBLIC_* build var (same contract as the storefront). */
const env = (k: string | undefined, d: string) =>
  k && k.trim() ? k.trim() : d;

export const BRAND = {
  name: env(process.env.NEXT_PUBLIC_BRAND_NAME, 'فروشگاه'),
  tagline: env(process.env.NEXT_PUBLIC_BRAND_TAGLINE, ''),
  logo: env(process.env.NEXT_PUBLIC_BRAND_LOGO, '/images/logo.png?v=2'),
  theme: env(process.env.NEXT_PUBLIC_BRAND_THEME, 'default'),
  key: env(process.env.NEXT_PUBLIC_BRAND_KEY, 'mkt'),
  shopUrl: env(process.env.NEXT_PUBLIC_SHOP_URL, 'http://shop.local').replace(
    /\/$/,
    '',
  ),
} as const;

export const bk = (name: string) => `${BRAND.key}_${name}`;

/** Browser UI colour (address bar / PWA) per theme; follows NEXT_PUBLIC_BRAND_THEME. */
const THEME_COLORS: Record<string, string> = { 'tobacco-lounge': '#3d2817' };
export const THEME_COLOR = env(
  process.env.NEXT_PUBLIC_BRAND_THEME_COLOR,
  THEME_COLORS[BRAND.theme] || '#ffffff',
);
