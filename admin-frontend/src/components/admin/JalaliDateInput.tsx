'use client';

import { useEffect, useId, useRef, useState } from 'react';
import { gregorianToJalali, jalaliDateToIso } from '@/lib/jalali-date';
import { toPersianDigits } from '@/lib/digits';

function isoToJalali(value: string): string {
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return '';
  const [year, month, day] = match.slice(1).map(Number);
  const [jy, jm, jd] = gregorianToJalali(year, month, day);
  return toPersianDigits(`${jy}/${String(jm).padStart(2, '0')}/${String(jd).padStart(2, '0')}`);
}

export default function JalaliDateInput({
  value,
  onChange,
  label,
  min,
  max,
}: {
  value: string;
  onChange: (isoDate: string) => void;
  label: string;
  min?: string;
  max?: string;
}) {
  const id = useId();
  const previousValue = useRef(value);
  const [focused, setFocused] = useState(false);
  const [draft, setDraft] = useState(isoToJalali(value));
  const [error, setError] = useState('');

  useEffect(() => {
    if (previousValue.current !== value) {
      previousValue.current = value;
      if (!focused) setDraft(isoToJalali(value));
    }
  }, [value, focused]);

  function parse(next: string): string | null {
    if (!next.trim()) {
      setError('');
      return '';
    }
    try {
      const iso = jalaliDateToIso(next);
      if ((min && iso < min) || (max && iso > max)) {
        setError('تاریخ خارج از بازهٔ مجاز است.');
        return null;
      }
      setError('');
      return iso;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تاریخ شمسی معتبر نیست.');
      return null;
    }
  }

  return (
    <label className="stack" style={{ gap: 2 }}>
      <span className="label" id={`${id}-label`}>{label}</span>
      <input
        id={id}
        className="input"
        type="text"
        inputMode="numeric"
        dir="ltr"
        placeholder="مثلاً ۱۴۰۵/۰۹/۲۰"
        aria-label={label}
        aria-invalid={!!error || undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        value={draft}
        onFocus={() => setFocused(true)}
        onChange={(event) => {
          setDraft(event.target.value);
          if (event.target.value.trim()) parse(event.target.value);
          else setError('');
        }}
        onKeyDown={(event) => {
          if (event.key !== 'Enter') return;
          event.preventDefault();
          const iso = parse(event.currentTarget.value);
          if (iso !== null) onChange(iso);
        }}
        onBlur={(event) => {
          setFocused(false);
          const iso = parse(event.target.value);
          if (iso !== null) onChange(iso);
        }}
      />
      {error && <span id={`${id}-error`} className="field-error" role="alert">{error}</span>}
    </label>
  );
}
