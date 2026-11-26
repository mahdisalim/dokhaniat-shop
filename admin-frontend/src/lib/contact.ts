export type ContactEntry = { value: string; label?: string };

export type SiteContact = {
  phone?: string;
  email?: string;
  address?: string;
  phones?: ContactEntry[];
  emails?: ContactEntry[];
  addresses?: ContactEntry[];
  whatsapp?: string;
  hours?: string;
  consult_url?: string;
  consult_label?: string;
};

export function contactEntries(list?: ContactEntry[] | null, scalar?: string): ContactEntry[] {
  const seen = new Set<string>();
  const out: ContactEntry[] = [];
  for (const it of list || []) {
    const value = (it?.value || '').trim();
    if (!value || seen.has(value)) continue;
    seen.add(value);
    const label = (it.label || '').trim();
    out.push(label ? { value, label } : { value });
  }
  const s = (scalar || '').trim();
  if (!out.length && s) out.push({ value: s });
  return out;
}

function faToAsciiDigits(s: string): string {
  return s
    .replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)));
}

export function telHref(value: string): string {
  const n = faToAsciiDigits(value).replace(/[^\d+]/g, '').replace(/(?!^)\+/g, '');
  return n ? `tel:${n}` : `tel:${value.trim()}`;
}

export function mailtoHref(value: string): string {
  return `mailto:${value.trim()}`;
}

/** Editor rows: a provided list (even empty) wins. Scalar is used only when the list is missing. */
export function editorItems(list?: ContactEntry[] | null, scalar?: string): ContactEntry[] {
  if (Array.isArray(list)) {
    return list.map((it) => ({ value: it?.value || '', label: it?.label || '' }));
  }
  const s = (scalar || '').trim();
  return s ? [{ value: s }] : [];
}

export function firstValue(items: ContactEntry[]): string {
  for (const it of items || []) {
    const v = (it?.value || '').trim();
    if (v) return v;
  }
  return '';
}
