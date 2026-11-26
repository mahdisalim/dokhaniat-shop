'use client';

/** Two-or-more option segmented control (radio group semantics, 44px targets). */
export default function Tabs<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: { key: T; label: string; disabled?: boolean; hint?: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="vp-tabs" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.key} type="button" role="radio" aria-checked={value === o.key} disabled={o.disabled}
          title={o.hint} className={value === o.key ? 'on' : ''} onClick={() => onChange(o.key)}>
          {o.label}{o.disabled && o.hint ? <small> (به‌زودی)</small> : null}
        </button>
      ))}
    </div>
  );
}
