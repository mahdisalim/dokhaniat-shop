'use client';
import JalaliDateInput from '@/components/admin/JalaliDateInput';
/** From/to date filter used by the admin lists (#36). Values are YYYY-MM-DD (Tehran day). */
export default function DateRange({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  return (
    <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
      <JalaliDateInput label="از تاریخ" value={from} max={to || undefined} onChange={(value) => onChange(value, to)} />
      <JalaliDateInput label="تا تاریخ" value={to} min={from || undefined} onChange={(value) => onChange(from, value)} />
      {(from || to) && <button type="button" className="btn sm ghost" onClick={() => onChange('', '')}>پاک کردن تاریخ</button>}
    </div>
  );
}
