'use client';
import type { ContactEntry } from '@/lib/contact';

export default function ContactListEditor({
  title,
  hint,
  items,
  onChange,
  valueDir = 'rtl',
  valuePlaceholder,
  labelPlaceholder = 'برچسب (اختیاری، مثلاً دفتر تهران)',
  addLabel = 'افزودن',
}: {
  title: string;
  hint?: string;
  items: ContactEntry[];
  onChange: (next: ContactEntry[]) => void;
  valueDir?: 'rtl' | 'ltr';
  valuePlaceholder?: string;
  labelPlaceholder?: string;
  addLabel?: string;
}) {
  const rows = items;

  function setRow(i: number, patch: Partial<ContactEntry>) {
    const next = rows.map((r, j) => (j === i ? { ...r, ...patch } : r));
    onChange(next);
  }
  function remove(i: number) {
    onChange(rows.filter((_, j) => j !== i));
  }
  function move(i: number, dir: -1 | 1) {
    const j = i + dir;
    if (j < 0 || j >= rows.length) return;
    const next = [...rows];
    [next[i], next[j]] = [next[j], next[i]];
    onChange(next);
  }

  return (
    <div className="cms-wide stack" style={{ gap: '0.5rem' }}>
      <div>
        <div className="label">{title}</div>
        {hint ? <p className="muted" style={{ margin: '0.15rem 0 0', fontSize: 13 }}>{hint}</p> : null}
      </div>
      {rows.map((row, i) => (
        <div key={i} className="contact-list-row">
          <input
            className="input"
            value={row.label || ''}
            placeholder={labelPlaceholder}
            onChange={(e) => setRow(i, { label: e.target.value })}
            aria-label="برچسب"
          />
          <input
            className="input"
            dir={valueDir}
            value={row.value || ''}
            placeholder={valuePlaceholder}
            onChange={(e) => setRow(i, { value: e.target.value })}
            aria-label={title}
          />
          <div className="contact-list-actions">
            <button type="button" className="btn sm secondary" disabled={i === 0} onClick={() => move(i, -1)} aria-label="بالا">↑</button>
            <button type="button" className="btn sm secondary" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label="پایین">↓</button>
            <button type="button" className="btn sm secondary" onClick={() => remove(i)}>حذف</button>
          </div>
        </div>
      ))}
      {rows.length === 0 && <p className="muted" style={{ margin: 0 }}>موردی ثبت نشده است.</p>}
      <button
        type="button"
        className="btn sm secondary"
        style={{ alignSelf: 'flex-start' }}
        onClick={() => onChange([...rows, { value: '', label: '' }])}
      >
        {addLabel}
      </button>
    </div>
  );
}
