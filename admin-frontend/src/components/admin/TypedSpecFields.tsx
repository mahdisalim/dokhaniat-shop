'use client';
import { fieldsForType, isEmptyValue, type Schema, type SchemaField } from '@/lib/schema';

type Vals = Record<string, unknown>;

/** Dynamic spec form driven by the admin-managed schema (type fields + common fields). Empty = hidden on the site. */
export default function TypedSpecFields({ schema, typeKey, values, onChange }: {
  schema: Schema | null; typeKey: string; values: Vals; onChange: (key: string, v: unknown) => void;
}) {
  const fields = fieldsForType(schema, typeKey);
  if (!fields.length) return <p className="muted" style={{ margin: 0, fontSize: 13 }}>برای این نوع محصول هنوز فیلدی تعریف نشده است.</p>;
  const groups: { name: string; fields: SchemaField[] }[] = [];
  for (const f of fields) {
    const g = f.group_fa || 'سایر';
    let row = groups.find((x) => x.name === g);
    if (!row) { row = { name: g, fields: [] }; groups.push(row); }
    row.fields.push(f);
  }
  const filled = fields.filter((f) => !isEmptyValue(values[f.key])).length;
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {filled} از {fields.length} فیلد پر شده است. فیلدهای خالی در فروشگاه نمایش داده نمی‌شوند.
      </p>
      {groups.map((g) => (
        <fieldset key={g.name} className="cms-sub" style={{ margin: 0 }}>
          <legend style={{ fontWeight: 600, padding: '0 .35rem' }}>{g.name}</legend>
          <div className="cms-grid">
            {g.fields.map((f) => <FieldInput key={`${f.type_key}:${f.key}`} f={f} v={values[f.key]} set={(v) => onChange(f.key, v)} />)}
          </div>
        </fieldset>
      ))}
    </div>
  );
}

function FieldInput({ f, v, set }: { f: SchemaField; v: unknown; set: (v: unknown) => void }) {
  const id = `spec-${f.type_key}-${f.key}`;
  const fieldLabel = f.label_fa?.trim() || 'مقدار';
  const label = (
    <label className="label" htmlFor={id}>
      {fieldLabel}{f.unit ? <span className="muted"> ({f.unit})</span> : null}
    </label>
  );
  const help = f.help_fa ? <span className="muted" style={{ fontSize: 12 }}>{f.help_fa}</span> : null;
  const optionValues = f.options.map((o) => o.value);
  if (f.kind === 'bool') {
    const val = v === true ? '1' : v === false ? '0' : '';
    return (
      <div className="stack" style={{ gap: 4 }}>
        {label}
        <select id={id} className="input" value={val} onChange={(e) => set(e.target.value === '' ? '' : e.target.value === '1')}>
          <option value="">— نامشخص —</option>
          <option value="1">بله</option>
          <option value="0">خیر</option>
        </select>
        {help}
      </div>
    );
  }
  if (f.kind === 'enum') {
    const cur = v == null ? '' : String(v);
    return (
      <div className="stack" style={{ gap: 4 }}>
        {label}
        <select id={id} className="input" value={cur} onChange={(e) => set(e.target.value)}>
          <option value="">— انتخاب نشده —</option>
          {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          {cur && !optionValues.includes(cur) && <option value={cur}>{cur} (خارج از گزینه‌ها)</option>}
        </select>
        {help}
      </div>
    );
  }
  if (f.kind === 'multi') {
    const cur = Array.isArray(v) ? v.map(String) : v ? [String(v)] : [];
    const toggle = (val: string) => set(cur.includes(val) ? cur.filter((x) => x !== val) : [...cur, val]);
    return (
      <div className="stack cms-wide" style={{ gap: 4 }}>
        <span className="label">{fieldLabel}</span>
        <div className="row" style={{ flexWrap: 'wrap', gap: '4px 14px' }}>
          {f.options.map((o) => (
            <label key={o.value} className="cms-check"><input type="checkbox" checked={cur.includes(o.value)} onChange={() => toggle(o.value)} /> {o.label}</label>
          ))}
          {cur.filter((x) => !optionValues.includes(x)).map((x) => (
            <label key={x} className="cms-check"><input type="checkbox" checked onChange={() => toggle(x)} /> {x} <span className="muted">(خارج از گزینه‌ها)</span></label>
          ))}
          {!f.options.length && <span className="muted" style={{ fontSize: 13 }}>گزینه‌ای تعریف نشده؛ از «انواع محصول و مشخصات» اضافه کنید.</span>}
        </div>
        {help}
      </div>
    );
  }
  return (
    <div className="stack" style={{ gap: 4 }}>
      {label}
      <input id={id} className="input" aria-label={fieldLabel} inputMode={f.kind === 'number' ? 'decimal' : undefined} dir={f.kind === 'number' ? 'ltr' : undefined}
        value={v == null ? '' : String(v)} onChange={(e) => set(e.target.value)} />
      {help}
    </div>
  );
}
