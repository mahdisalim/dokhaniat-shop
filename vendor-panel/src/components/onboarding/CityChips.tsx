'use client';
import { useState } from 'react';
import { IR_CITIES } from './types';

/** Chip input for coverage cities (free text + suggestions). */
export default function CityChips({ id, value, onChange }: { id: string; value: string[]; onChange: (v: string[]) => void }) {
  const [txt, setTxt] = useState('');
  const add = (c: string) => {
    const v = c.trim();
    if (v && !value.includes(v)) onChange([...value, v]);
    setTxt('');
  };
  return (
    <div className="stack" style={{ gap: 'var(--space-2)' }}>
      <div className="row" style={{ flexWrap: 'nowrap' }}>
        <input id={id} className="input" list={`${id}-list`} value={txt} placeholder="نام شهر را بنویسید"
          onChange={(e) => setTxt(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === '،' || e.key === ',') { e.preventDefault(); add(txt); } }} />
        <button type="button" className="btn secondary sm" onClick={() => add(txt)} disabled={!txt.trim()}>افزودن</button>
      </div>
      <datalist id={`${id}-list`}>{IR_CITIES.map((c) => <option key={c} value={c} />)}</datalist>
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
