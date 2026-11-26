/** White-label: every brand value is a NEXT_PUBLIC_* build var (same contract as the storefront). */
const env = (k: string | undefined, d: string) => (k && k.trim() ? k.trim() : d);

export const BRAND = {
  name: env(process.env.NEXT_PUBLIC_BRAND_NAME, 'بازارچه'),
  theme: env(process.env.NEXT_PUBLIC_BRAND_THEME, 'tobacco-lounge'),
  key: env(process.env.NEXT_PUBLIC_BRAND_KEY, 'mkt'),
  shopUrl: env(process.env.NEXT_PUBLIC_SHOP_URL, 'http://shop.local').replace(/\/$/, ''),
} as const;

export const bk = (name: string) => `${BRAND.key}_${name}`;
