'use client';
/** From/to date filter used by the admin lists (#36). Values are YYYY-MM-DD (Tehran day). */
export default function DateRange({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  return (
    <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
      <label className="stack" style={{ gap: 2 }}>
        <span className="label">از تاریخ</span>
        <input type="date" className="input" value={from} max={to || undefined} onChange={(e) => onChange(e.target.value, to)} aria-label="از تاریخ" />
      </label>
      <label className="stack" style={{ gap: 2 }}>
        <span className="label">تا تاریخ</span>
        <input type="date" className="input" value={to} min={from || undefined} onChange={(e) => onChange(from, e.target.value)} aria-label="تا تاریخ" />
      </label>
      {(from || to) && <button type="button" className="btn sm ghost" onClick={() => onChange('', '')}>پاک کردن تاریخ</button>}
    </div>
  );
}
