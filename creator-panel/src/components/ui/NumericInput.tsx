'use client';

import { useEffect, useRef, useState, type InputHTMLAttributes } from 'react';
import { formatPersianNumber, normalizeDigits, toPersianDigits } from '@/lib/digits';

type NumericInputProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'onChange' | 'min' | 'max'> & {
  value: number | null;
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  ariaLabel: string;
  grouping?: boolean;
};

function formatNumericValue(value: number | null, grouping: boolean) {
  return grouping ? formatPersianNumber(value) : toPersianDigits(String(value ?? ''));
}

function NumericInput({ value, onChange, min, max, ariaLabel, grouping = false, className = 'input', ...props }: NumericInputProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [focused, setFocused] = useState(false);
  const [draft, setDraft] = useState(formatNumericValue(value, grouping));

  useEffect(() => {
    if (!focused) setDraft(formatNumericValue(value, grouping));
  }, [value, focused, grouping]);

  const invalid = value !== null && ((min !== undefined && value < min) || (max !== undefined && value > max));
  const error = value !== null && min !== undefined && value < min
    ? `مقدار باید حداقل ${formatPersianNumber(min)} باشد.`
    : value !== null && max !== undefined && value > max
      ? `مقدار باید حداکثر ${formatPersianNumber(max)} باشد.`
      : '';

  useEffect(() => { inputRef.current?.setCustomValidity(error); }, [error]);

  return (
    <span className="numeric-input">
      <input
        ref={inputRef}
        {...props}
        type="text"
        inputMode={props.inputMode ?? 'numeric'}
        className={className}
        value={draft}
        aria-label={ariaLabel}
        aria-invalid={invalid || undefined}
        onFocus={(event) => {
          setFocused(true);
          setDraft(toPersianDigits(String(value ?? '')));
          props.onFocus?.(event);
        }}
        onChange={(event) => {
          const raw = normalizeDigits(event.currentTarget.value).replace(/[\s,٬]/g, '').replace(/[^0-9-]/g, '');
          setDraft(toPersianDigits(raw));
          const parsed = Number(raw);
          if (raw !== '' && Number.isFinite(parsed)) onChange(parsed);
          else onChange(null);
        }}
        onBlur={(event) => {
          setFocused(false);
          setDraft(formatNumericValue(value, grouping));
          props.onBlur?.(event);
        }}
      />
      {error && <span className="field-error" role="alert">{error}</span>}
    </span>
  );
}

export function MoneyInput(props: NumericInputProps) {
  return <NumericInput {...props} grouping />;
}

export function NumberInput(props: NumericInputProps) {
  return <NumericInput {...props} grouping={false} />;
}
