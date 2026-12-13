'use client';

import { useState } from 'react';

type Props = {
  id: string;
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
  required?: boolean;
};

const normalize = (value: string) => value.trim().replace(/ي/g, 'ی').replace(/ك/g, 'ک').toLocaleLowerCase('fa');

export default function LocationSelect({ id, label, value, options, onChange, required }: Props) {
  const [query, setQuery] = useState('');
  const normalizedQuery = normalize(query);
  const visibleOptions = normalizedQuery
    ? options.filter((option) => normalize(option).includes(normalizedQuery))
    : options;
  const keepCurrent = Boolean(value) && !visibleOptions.includes(value);

  return (
    <div className="stack" style={{ gap: 6 }}>
      <label className="label" htmlFor={id}>{label}</label>
      <input
        className="input"
        type="search"
        aria-label={`جست‌وجوی ${label}`}
        placeholder="برای پیدا کردن، نام را بنویسید"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      <select
        id={id}
        className="input"
        value={value}
        onChange={(event) => { setQuery(''); onChange(event.target.value); }}
        required={required}
      >
        <option value="">انتخاب {label}</option>
        {keepCurrent && <option value={value}>مقدار ثبت‌شده: {value}</option>}
        {visibleOptions.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    </div>
  );
}
