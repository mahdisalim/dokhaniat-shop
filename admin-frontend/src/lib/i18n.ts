import fa from '@/i18n/fa.json';
import { BRAND } from '@/lib/brand';

export type Dict = typeof fa;
// Brand strings come from config (lib/brand.ts); fa.json holds neutral UI text only.
export const t: Dict = { ...fa, brand: BRAND.name, tagline: BRAND.tagline };

export function formatToman(n: number): string {
  return new Intl.NumberFormat('fa-IR').format(n);
}

export { formatJalali } from './jalali-display';
