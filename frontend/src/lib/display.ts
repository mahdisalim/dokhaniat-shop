/** Storefront display helpers — strip admin-only markers from demo copy. */
const EDITABLE_RE = /\s*\(قابل ویرایش\)\s*/g;
const EDITABLE_INLINE = /قابل ویرایش/g;

export function storefrontText(s: string | null | undefined): string {
  if (!s) return '';
  return s
    .replace(EDITABLE_RE, ' ')
    .replace(/\s*—\s*محتوا قابل ویرایش\s*/g, '')
    .replace(/\s*قابل ویرایش‌اند\.?/g, '')
    .replace(/\s*قابل ویرایش‌اند/g, '')
    .replace(/\s*با برچسب «قابل ویرایش»[^.]*\.?/g, '')
    .replace(/\s*متن کاملاً قابل ویرایش است\.?/g, '')
    .replace(/\s*قابل ویرایش\s*/g, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export function storefrontName(s: string | null | undefined): string {
  if (!s) return '';
  return s.replace(EDITABLE_RE, '').replace(/\s{2,}/g, ' ').trim();
}

export function toFaDigits(n: number | string): string {
  return String(n).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}

const FA_ASCII_DIGITS = '۰۱۲۳۴۵۶۷۸۹';
const AR_ASCII_DIGITS = '٠١٢٣٤٥٦٧٨٩';

/** Convert Persian / Arabic-Indic digits to ASCII. */
export function toAsciiDigits(s: string): string {
  return String(s || '')
    .replace(/[۰-۹]/g, (d) => String(FA_ASCII_DIGITS.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String(AR_ASCII_DIGITS.indexOf(d)));
}

export function parseCompareAt(specs_json?: string | null): number | null {
  if (!specs_json) return null;
  try {
    const o = typeof specs_json === 'string' ? JSON.parse(specs_json) : specs_json;
    const raw = o?.compare_at ?? o?.['قیمت قبل'] ?? o?.compare_at_toman;
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  } catch {
    return null;
  }
}

export function discountPercent(price: number, compareAt: number | null): number | null {
  if (!compareAt || compareAt <= price) return null;
  return Math.round(((compareAt - price) / compareAt) * 100);
}
