'use client';

export type ProductContent = {
  overview?: string; compatibility?: string; installation?: string;
  features?: string[]; in_box?: string[]; use_cases?: string[];
  faq?: { q: string; a: string }[]; downloads?: { label: string; url: string }[];
};

export function parseContent(raw: unknown): ProductContent {
  try {
    const o = typeof raw === 'string' ? JSON.parse(raw || '{}') : raw;
    return o && typeof o === 'object' && !Array.isArray(o) ? (o as ProductContent) : {};
  } catch { return {}; }
}

const TEXTS: { key: 'overview' | 'compatibility' | 'installation'; label: string }[] = [
  { key: 'overview', label: 'نمای کلی' },
  { key: 'compatibility', label: 'سازگاری' },
  { key: 'installation', label: 'نصب و راه‌اندازی' },
];
const LISTS: { key: 'features' | 'in_box' | 'use_cases'; label: string }[] = [
  { key: 'features', label: 'ویژگی‌ها' },
  { key: 'in_box', label: 'اقلام داخل جعبه' },
  { key: 'use_cases', label: 'کاربردها' },
];

/** Product page sections (all optional; empty sections are hidden on the storefront). */
export default function ProductContentEditor({ value, onChange }: { value: ProductContent; onChange: (v: ProductContent) => void }) {
  const set = (patch: Partial<ProductContent>) => onChange({ ...value, ...patch });
  const faq = value.faq || [];
  const dl = value.downloads || [];
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>همهٔ بخش‌ها اختیاری‌اند؛ بخش خالی در صفحهٔ محصول نمایش داده نمی‌شود.</p>
      {TEXTS.map((t) => (
        <div key={t.key} className="stack" style={{ gap: 4 }}>
          <label className="label" htmlFor={`pc-${t.key}`}>{t.label}</label>
          <textarea id={`pc-${t.key}`} className="input" rows={3} value={value[t.key] || ''} onChange={(e) => set({ [t.key]: e.target.value })} />
        </div>
      ))}
      {LISTS.map((t) => (
        <div key={t.key} className="stack" style={{ gap: 4 }}>
          <label className="label" htmlFor={`pc-${t.key}`}>{t.label} <span className="muted">(هر مورد در یک خط)</span></label>
          <textarea id={`pc-${t.key}`} className="input" rows={3} value={(value[t.key] || []).join('\n')}
            onChange={(e) => set({ [t.key]: e.target.value.split('\n') })} />
        </div>
      ))}
      <div className="stack" style={{ gap: 6 }}>
        <span className="label">پرسش‌های متداول</span>
        {faq.map((it, i) => (
          <div key={i} className="cms-sub">
            <input className="input" placeholder="پرسش" value={it.q} onChange={(e) => set({ faq: faq.map((x, j) => j === i ? { ...x, q: e.target.value } : x) })} />
            <textarea className="input" rows={2} placeholder="پاسخ" value={it.a} onChange={(e) => set({ faq: faq.map((x, j) => j === i ? { ...x, a: e.target.value } : x) })} />
            <button type="button" className="btn sm ghost" style={{ alignSelf: 'flex-start' }} onClick={() => set({ faq: faq.filter((_, j) => j !== i) })}>حذف</button>
          </div>
        ))}
        <button type="button" className="btn sm secondary" style={{ alignSelf: 'flex-start' }} onClick={() => set({ faq: [...faq, { q: '', a: '' }] })}>+ پرسش</button>
      </div>
      <div className="stack" style={{ gap: 6 }}>
        <span className="label">دانلودها <span className="muted">(آدرس http(s) یا مسیر داخل سایت)</span></span>
        {dl.map((it, i) => (
          <div key={i} className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <input className="input" style={{ flex: '1 1 160px' }} placeholder="عنوان (مثلاً راهنمای نصب)" value={it.label} onChange={(e) => set({ downloads: dl.map((x, j) => j === i ? { ...x, label: e.target.value } : x) })} />
            <input className="input" style={{ flex: '1 1 200px' }} dir="ltr" placeholder="https://…" value={it.url} onChange={(e) => set({ downloads: dl.map((x, j) => j === i ? { ...x, url: e.target.value } : x) })} />
            <button type="button" className="btn sm ghost" onClick={() => set({ downloads: dl.filter((_, j) => j !== i) })}>حذف</button>
          </div>
        ))}
        <button type="button" className="btn sm secondary" style={{ alignSelf: 'flex-start' }} onClick={() => set({ downloads: [...dl, { label: '', url: '' }] })}>+ فایل</button>
      </div>
    </div>
  );
}
