'use client';
import { useState } from 'react';
import { IR_CITIES } from '@/lib/iran-locations';

/** Searchable city suggestions plus existing/free-text coverage values. */
export default function CityChips({ id, value, onChange }: { id: string; value: string[]; onChange: (v: string[]) => void }) {
  const [query, setQuery] = useState('');
  const add = (c: string) => {
    const v = c.trim();
    if (v && !value.includes(v)) onChange([...value, v]);
    setQuery('');
  };
  const normalizedQuery = query.trim().replace(/ي/g, 'ی').replace(/ك/g, 'ک').toLocaleLowerCase('fa');
  const cityOptions = normalizedQuery
    ? IR_CITIES.filter((city) => city.replace(/ي/g, 'ی').replace(/ك/g, 'ک').toLocaleLowerCase('fa').includes(normalizedQuery))
    : IR_CITIES;
  return (
    <div className="stack" style={{ gap: 'var(--space-2)' }}>
      <label className="label" htmlFor={`${id}-search`}>جست‌وجوی شهر</label>
      <input id={`${id}-search`} className="input" type="search" value={query} placeholder="نام شهر را جست‌وجو کنید" onChange={(event) => setQuery(event.target.value)} />
      <select id={id} className="input" value="" aria-label="افزودن شهر تحت پوشش" onChange={(event) => add(event.target.value)}>
        <option value="">انتخاب شهر برای افزودن</option>
        {cityOptions.map((city) => <option key={city} value={city} disabled={value.includes(city)}>{city}</option>)}
      </select>
      <div className="row" style={{ gap: 'var(--space-2)' }}>
        {!value.includes('سراسر کشور') && <button type="button" className="vp-chip add" onClick={() => add('سراسر کشور')}>+ سراسر کشور</button>}
        {value.map((c) => (
          <span key={c} className="vp-chip">{c}
            <button type="button" aria-label={`حذف ${c}`} onClick={() => onChange(value.filter((x) => x !== c))}>×</button>
          </span>
        ))}
      </div>
    </div>
  );
}
