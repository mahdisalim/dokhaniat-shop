'use client';
import { useEffect, useState } from 'react';
import { isoToJalaliParts, JALALI_MONTHS, jalaliPartsToIso, toJalali } from '@/lib/jalali';

/** Jalali day / month / year selects that read and write an ISO (Gregorian) date. */
export default function JalaliDate({ id, label, value, onChange, required, yearsAhead = 12 }: {
  id: string; label: string; value: string; onChange: (iso: string) => void; required?: boolean; yearsAhead?: number;
}) {
  const now = new Date();
  const [cy] = toJalali(now.getFullYear(), now.getMonth() + 1, now.getDate());
  const init = isoToJalaliParts(value);
  const [y, setY] = useState(init ? init[0] : 0);
  const [m, setM] = useState(init ? init[1] : 0);
  const [d, setD] = useState(init ? init[2] : 0);
  useEffect(() => {
    if (y && m && d) {
      const max = m <= 6 ? 31 : m < 12 ? 30 : isoToJalaliParts(jalaliPartsToIso(y, 12, 30))?.[1] === 12 ? 30 : 29;
      if (d > max) setD(max);
      onChange(jalaliPartsToIso(y, m, Math.min(d, max)));
    } else onChange('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [y, m, d]);
  const years = Array.from({ length: yearsAhead + 3 }, (_, i) => cy - 2 + i);
  if (init && !years.includes(init[0])) years.unshift(init[0]);
  const fa = (n: number) => n.toLocaleString('fa-IR', { useGrouping: false });
  return (
    <fieldset className="vp-jdate">
      <legend className="label">{label}</legend>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <select id={`${id}-d`} aria-label={`${label}: روز`} className="input" style={{ width: 'auto' }} value={d} onChange={(e) => setD(+e.target.value)} required={required}>
          <option value={0}>روز</option>
          {Array.from({ length: 31 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{fa(n)}</option>)}
        </select>
        <select id={`${id}-m`} aria-label={`${label}: ماه`} className="input" style={{ width: 'auto' }} value={m} onChange={(e) => setM(+e.target.value)} required={required}>
          <option value={0}>ماه</option>
          {JALALI_MONTHS.map((n, i) => <option key={n} value={i + 1}>{n}</option>)}
        </select>
        <select id={`${id}-y`} aria-label={`${label}: سال`} className="input" style={{ width: 'auto' }} value={y} onChange={(e) => setY(+e.target.value)} required={required}>
          <option value={0}>سال</option>
          {years.map((n) => <option key={n} value={n}>{fa(n)}</option>)}
        </select>
      </div>
    </fieldset>
  );
}
