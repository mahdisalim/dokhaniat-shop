'use client';

import { useEffect, useId, useRef, useState, type InputHTMLAttributes } from 'react';
import { asciiDigits } from '@/lib/digits';
import { toFaDigits } from '@/lib/display';

type NumericInputProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'onChange' | 'min' | 'max' | 'inputMode'> & {
  value: number | null;
  onValueChange: (value: number | null) => void;
  min?: number;
  max?: number;
  minMessage?: string;
  maxMessage?: string;
  kind: 'money' | 'number';
};

function formatted(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '';
  return new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 0 }).format(value);
}

function NumericInput({ value, onValueChange, min, max, minMessage, maxMessage, kind, className = 'input', ...props }: NumericInputProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const hintId = useId();
  const [focused, setFocused] = useState(false);
  const [draft, setDraft] = useState(() => formatted(value));
  const amount = value === null ? null : Number(value);
  const error = amount !== null && min !== undefined && amount < min
    ? minMessage || (kind === 'money' ? `حداقل مبلغ ${min.toLocaleString('fa-IR')} تومان است.` : `حداقل مقدار ${min.toLocaleString('fa-IR')} است.`)
    : amount !== null && max !== undefined && amount > max
      ? maxMessage || (kind === 'money' ? `حداکثر مبلغ ${max.toLocaleString('fa-IR')} تومان است.` : `حداکثر مقدار ${max.toLocaleString('fa-IR')} است.`)
      : amount !== null && !Number.isSafeInteger(amount) ? 'عدد واردشده در محدودهٔ مجاز نیست.' : '';

  useEffect(() => {
    if (!focused) setDraft(formatted(value));
  }, [value, focused]);
  useEffect(() => { inputRef.current?.setCustomValidity(error); }, [error]);

  return <>
    <input {...props} ref={inputRef} className={className} type="text" inputMode="numeric"
      value={focused ? draft : formatted(value)}
      aria-invalid={error ? true : props['aria-invalid']}
      aria-describedby={error ? `${props['aria-describedby'] || ''} ${hintId}`.trim() : props['aria-describedby']}
      onFocus={(event) => { setFocused(true); setDraft(value === null ? '' : toFaDigits(value)); props.onFocus?.(event); }}
      onChange={(event) => {
        const next = asciiDigits(event.currentTarget.value).replace(/\D/g, '');
        setDraft(toFaDigits(next));
        onValueChange(next ? Number(next) : null);
      }}
      onBlur={(event) => { setFocused(false); setDraft(formatted(value)); props.onBlur?.(event); }} />
    {error && <small id={hintId} className="field-error" role="alert">{error}</small>}
  </>;
}

export function MoneyInput(props: Omit<NumericInputProps, 'kind'>) { return <NumericInput {...props} kind="money" />; }
export function NumberInput(props: Omit<NumericInputProps, 'kind'>) { return <NumericInput {...props} kind="number" />; }
