/** Server-safe site helpers (not a client module): used by the root layout and the header. */
import { t } from '@/lib/i18n';
import { BRAND } from '@/lib/brand';
import { storefrontName } from '@/lib/display';

export type HeaderSite = { name: string; logo: string; nav: { label: string; href: string }[] };

export function normalizeHeaderSite(raw: Partial<HeaderSite> | null | undefined): HeaderSite {
  return {
    name: storefrontName(raw?.name || '') || t.brand,
    logo: raw?.logo || BRAND.logo,
    nav: (raw?.nav || []).map((n) => ({ ...n, label: storefrontName(n.label) })),
  };
}
