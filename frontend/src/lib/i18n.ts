import fa from '@/i18n/fa.json';
import { BRAND } from '@/lib/brand';

export type Dict = typeof fa;
// Brand strings come from config (lib/brand.ts); fa.json holds neutral UI text only.
export const t: Dict = { ...fa, brand: BRAND.name, tagline: BRAND.tagline };

export function formatToman(n: number): string {
  return new Intl.NumberFormat('fa-IR').format(n);
}

/** Convert Gregorian Date to Jalali display string (simple algorithm). */
export function formatJalali(iso: string | Date): string {
  const d = typeof iso === 'string' ? new Date(iso) : iso;
  if (Number.isNaN(d.getTime())) return '—';
  const g = { y: d.getFullYear(), m: d.getMonth() + 1, day: d.getDate() };
  const g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  let gy = g.y - 1600;
  let gm = g.m - 1;
  let gd = g.day - 1;
  let g_day_no = 365 * gy + Math.floor((gy + 3) / 4) - Math.floor((gy + 99) / 100) + Math.floor((gy + 399) / 400);
  g_day_no += g_d_m[gm] + gd;
  if (gm > 1 && ((gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0)) g_day_no++;
  let j_day_no = g_day_no - 79;
  const j_np = Math.floor(j_day_no / 12053);
  j_day_no %= 12053;
  let jy = 979 + 33 * j_np + 4 * Math.floor(j_day_no / 1461);
  j_day_no %= 1461;
  if (j_day_no >= 366) {
    jy += Math.floor((j_day_no - 366) / 365);
    j_day_no = (j_day_no - 366) % 365;
  }
  const jm = j_day_no < 186 ? 1 + Math.floor(j_day_no / 31) : 7 + Math.floor((j_day_no - 186) / 30);
  const jd = 1 + (j_day_no < 186 ? j_day_no % 31 : (j_day_no - 186) % 30);
  const faDigits = (n: number) => String(n).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
  return `${faDigits(jy)}/${faDigits(jm).padStart(2, '۰')}/${faDigits(jd).padStart(2, '۰')}`;
}
