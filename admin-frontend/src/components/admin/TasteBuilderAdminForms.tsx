'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';

type Row = Record<string, any>;
export type ResourceConfig = {
  title: string; path: string; idKey: string; canDelete?: boolean; readOnlyFields?: string[];
};
type Choice = { value: string; label: string };
type SourceKey = 'interfaces' | 'values' | 'slots' | 'dimensions' | 'tests' | 'productTypes' | 'products' | 'tagMaps';
type Sources = Record<SourceKey, Row[]>;
type FieldKind = 'text' | 'number' | 'boolean' | 'select' | 'choiceOrText' | 'multi' | 'textarea' | 'settingValue';
type FieldDef = {
  key: string; label: string; kind: FieldKind; source?: SourceKey | 'schemaFields' | 'tagKeys';
  options?: Choice[]; createOnly?: boolean; optional?: boolean; placeholder?: string;
};

const choices = (rows: Row[], key: string, label: (row: Row) => string): Choice[] => rows
  .filter((row) => row[key] !== undefined && row[key] !== null)
  .map((row) => ({ value: String(row[key]), label: label(row) }));

const staticChoices: Record<string, Choice[]> = {
  slotKind: [{ value: 'product', label: 'کالای محصول' }, { value: 'flavor_suggest', label: 'پیشنهاد طعم' }],
  interfaceKind: [{ value: 'enum', label: 'گزینه‌ای' }, { value: 'number', label: 'عددی' }],
  status: [
    { value: 'compatible', label: 'سازگار' }, { value: 'needs_adapter', label: 'نیازمند تبدیل' },
    { value: 'incompatible', label: 'ناسازگار' }, { value: 'unknown', label: 'نامشخص' },
  ],
  answerKind: [{ value: 'single', label: 'یک گزینه' }, { value: 'multiple', label: 'چند گزینه' }],
  ruleKind: [{ value: 'product_mapping', label: 'نگاشت نوع محصول' }, { value: 'answer_score', label: 'امتیاز پاسخ' }],
  effectMode: [{ value: 'hard', label: 'شرط اصلی' }, { value: 'soft', label: 'ترجیح' }],
};

function fieldsFor(resource: string): FieldDef[] {
  const active = { key: 'is_active', label: 'فعال', kind: 'boolean' as const };
  const order = { key: 'sort_order', label: 'ترتیب نمایش', kind: 'number' as const };
  switch (resource) {
    case 'slots': return [
      { key: 'key', label: 'کلید اسلات', kind: 'text', createOnly: true },
      { key: 'label_fa', label: 'نام نمایشی', kind: 'text' },
      { key: 'product_type_key', label: 'نوع محصول', kind: 'select', source: 'productTypes', optional: true },
      { key: 'kind', label: 'نوع مرحله', kind: 'select', options: staticChoices.slotKind },
      { key: 'is_optional', label: 'اختیاری', kind: 'boolean' },
      { key: 'required_interface_keys', label: 'رابط‌های لازم', kind: 'multi', source: 'interfaces' }, active, order,
    ];
    case 'interfaces': return [
      { key: 'key', label: 'کلید رابط', kind: 'text', createOnly: true },
      { key: 'label_fa', label: 'نام نمایشی', kind: 'text' },
      { key: 'kind', label: 'نوع مقدار', kind: 'select', options: staticChoices.interfaceKind },
      { key: 'unit', label: 'واحد', kind: 'text' }, active, order,
    ];
    case 'values': return [
      { key: 'interface_id', label: 'رابط', kind: 'select', source: 'interfaces' },
      { key: 'code', label: 'کد مقدار', kind: 'text' }, { key: 'label_fa', label: 'نام نمایشی', kind: 'text' }, active, order,
    ];
    case 'rules': return [
      { key: 'slot_a_id', label: 'اسلات اول', kind: 'select', source: 'slots' },
      { key: 'value_a_id', label: 'مقدار رابط اول', kind: 'select', source: 'values' },
      { key: 'slot_b_id', label: 'اسلات دوم', kind: 'select', source: 'slots' },
      { key: 'value_b_id', label: 'مقدار رابط دوم', kind: 'select', source: 'values' },
      { key: 'status', label: 'نتیجه', kind: 'select', options: staticChoices.status },
      { key: 'reason_fa', label: 'توضیح', kind: 'textarea' }, active,
    ];
    case 'overrides': return [
      { key: 'product_a_id', label: 'کالای اول', kind: 'select', source: 'products' },
      { key: 'product_b_id', label: 'کالای دوم', kind: 'select', source: 'products' },
      { key: 'status', label: 'نتیجه', kind: 'select', options: staticChoices.status },
      { key: 'reason_fa', label: 'توضیح', kind: 'textarea' }, active,
    ];
    case 'dimensions': return [
      { key: 'key', label: 'کلید بُعد', kind: 'text', createOnly: true },
      { key: 'label_fa', label: 'نام نمایشی', kind: 'text' }, active, order,
    ];
    case 'tag-maps': return [
      { key: 'product_type_key', label: 'نوع محصول', kind: 'select', source: 'productTypes' },
      { key: 'source_field_key', label: 'فیلد مشخصات', kind: 'select', source: 'schemaFields' },
      { key: 'source_value', label: 'مقدار مشخصات', kind: 'text' },
      { key: 'dimension_key', label: 'بُعد', kind: 'select', source: 'dimensions' },
      { key: 'tag_key', label: 'کلید برچسب', kind: 'choiceOrText', source: 'tagKeys' },
      { key: 'label_fa', label: 'نام برچسب', kind: 'text' }, active, order,
    ];
    case 'product-tags': return [
      { key: 'product_id', label: 'کالا', kind: 'select', source: 'products' },
      { key: 'dimension_key', label: 'بُعد', kind: 'select', source: 'dimensions' },
      { key: 'tag_key', label: 'کلید برچسب', kind: 'choiceOrText', source: 'tagKeys' },
      { key: 'label_fa', label: 'نام برچسب', kind: 'text' }, active, order,
    ];
    case 'type-rules': return [
      { key: 'test_type_key', label: 'نوع تست', kind: 'select', source: 'tests' },
      { key: 'rule_kind', label: 'نوع قاعده', kind: 'select', options: staticChoices.ruleKind },
      { key: 'product_type_key', label: 'نوع محصول', kind: 'select', source: 'productTypes', optional: true },
      { key: 'dimension_key', label: 'بُعد', kind: 'select', source: 'dimensions', optional: true },
      { key: 'option_value', label: 'گزینهٔ پاسخ', kind: 'text', optional: true },
      { key: 'score', label: 'امتیاز', kind: 'number', optional: true }, active, order,
    ];
    case 'settings': return [
      { key: 'key', label: 'کلید تنظیم', kind: 'choiceOrText', options: [
        { value: 'budget_ranges', label: 'بازه‌های بودجه' },
        { value: 'recommendation_limit', label: 'تعداد پیشنهادها' },
        { value: 'retake_after_days', label: 'فاصلهٔ انجام دوباره' },
      ], createOnly: true },
      { key: 'value', label: 'مقدار', kind: 'settingValue' }, active,
    ];
    case 'tests': return [
      { key: 'key', label: 'کلید تست', kind: 'text', createOnly: true },
      { key: 'title_fa', label: 'عنوان', kind: 'text' },
      { key: 'description_fa', label: 'توضیح', kind: 'textarea' },
      { key: 'enabled', label: 'فعال برای مشتری', kind: 'boolean' }, order,
    ];
    default: return [];
  }
}

function initialValue(field: FieldDef): unknown {
  if (field.kind === 'boolean') return false;
  if (field.kind === 'multi') return [];
  if (field.kind === 'number') return 0;
  if (field.kind === 'settingValue') return field.key === 'value' ? [] : '';
  return '';
}

async function loadSources(): Promise<Sources> {
  const endpoints: Record<SourceKey, string> = {
    interfaces: '/catalog/admin/hookah-builder/interfaces', values: '/catalog/admin/hookah-builder/values',
    slots: '/catalog/admin/hookah-builder/slots', dimensions: '/catalog/admin/taste/dimensions',
    tests: '/catalog/admin/taste/tests', productTypes: '/catalog/product-types',
    products: '/catalog/admin/products?page=1&page_size=200&is_active=true&sort=name&order=asc',
    tagMaps: '/catalog/admin/taste/tag-maps',
  };
  const entries = await Promise.all(Object.entries(endpoints).map(async ([key, endpoint]) => {
    try { return [key, await api<any>(endpoint)] as const; } catch { return [key, []] as const; }
  }));
  const result = Object.fromEntries(entries) as Sources;
  const productPayload: unknown = result.products;
  if (!Array.isArray(productPayload)) {
    const items = (productPayload as { items?: unknown } | null)?.items;
    result.products = Array.isArray(items) ? items as Row[] : [];
  }
  return result;
}

function sourceChoices(source: string | undefined, sources: Sources, schemaFields: Row[]): Choice[] {
  switch (source) {
    case 'interfaces': return choices(sources.interfaces, 'key', (row) => `${row.label_fa} (${row.key})`);
    case 'values': return choices(sources.values, 'id', (row) => `${row.label_fa} · ${row.code} · رابط ${row.interface_id}`);
    case 'slots': return choices(sources.slots, 'id', (row) => `${row.label_fa} (${row.key})`);
    case 'dimensions': return choices(sources.dimensions, 'key', (row) => `${row.label_fa} (${row.key})`);
    case 'tests': return choices(sources.tests, 'key', (row) => `${row.title_fa} (${row.key})`);
    case 'productTypes': return choices(sources.productTypes, 'key', (row) => `${row.label_fa} (${row.key})`);
    case 'products': return choices(sources.products, 'id', (row) => `${row.name_fa || row.sku || row.id} · ${row.id}`);
    case 'tagKeys': return [...new Map(sources.tagMaps.map((row) => [String(row.tag_key), { value: String(row.tag_key), label: `${row.label_fa} (${row.tag_key})` }])).values()];
    case 'schemaFields': return choices(schemaFields, 'key', (row) => `${row.label_fa} (${row.key})`);
    default: return [];
  }
}

function FieldInput({ field, value, onChange, sources, schemaFields, settingKey }: {
  field: FieldDef; value: any; onChange: (value: any) => void; sources: Sources; schemaFields: Row[]; settingKey?: string;
}) {
  const list = field.options || sourceChoices(field.source, sources, schemaFields);
  const current = value == null ? '' : String(value);
  const selectOptions = current && !list.some((item) => item.value === current)
    ? [...list, { value: current, label: `${current} (فعلی)` }] : list;
  const label = <span>{field.label}{field.optional ? ' (اختیاری)' : ''}</span>;

  if (field.kind === 'boolean') return <label className="cms-check"><input type="checkbox" checked={!!value} onChange={(event) => onChange(event.target.checked)} /> {field.label}</label>;
  if (field.kind === 'multi') {
    const selected = Array.isArray(value) ? value.map(String) : [];
    return <fieldset className="cms-sub stack"><legend>{field.label}</legend>
      {list.length ? <div className="row" style={{ flexWrap: 'wrap' }}>{list.map((item) => <label key={item.value} className="cms-check">
        <input type="checkbox" checked={selected.includes(item.value)} onChange={(event) => onChange(event.target.checked ? [...selected, item.value] : selected.filter((entry) => entry !== item.value))} /> {item.label}
      </label>)}</div> : <p className="muted">ابتدا رابط را در بخش «رابط‌ها» تعریف کنید.</p>}
    </fieldset>;
  }
  if (field.kind === 'select') return <label className="stack"><span>{label}</span><select className="input" value={current} onChange={(event) => {
    const raw = event.target.value;
    const numeric = ['interface_id', 'slot_a_id', 'slot_b_id', 'value_a_id', 'value_b_id', 'product_a_id', 'product_b_id', 'product_id'].includes(field.key);
    onChange(raw === '' ? null : numeric ? Number(raw) : raw);
  }}>
    <option value="">{field.optional ? '— بدون انتخاب —' : 'انتخاب کنید'}</option>
    {selectOptions.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
  </select></label>;
  if (field.kind === 'choiceOrText') {
    const custom = field.options || sourceChoices(field.source, sources, schemaFields);
    return <label className="stack"><span>{label}</span>
      {custom.length > 0 && <select className="input" value={custom.some((item) => item.value === current) ? current : '__custom__'} onChange={(event) => {
        if (event.target.value === '__custom__') onChange(''); else onChange(event.target.value);
      }}>
        <option value="">انتخاب کلید موجود</option>{custom.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}<option value="__custom__">تعریف کلید تازه…</option>
      </select>}
      {(!custom.length || !custom.some((item) => item.value === current)) && <input className="input" value={current} onChange={(event) => onChange(event.target.value)} placeholder="کلید تازه" />}
    </label>;
  }
  if (field.kind === 'settingValue') {
    if (settingKey === 'budget_ranges') {
      const ranges = Array.isArray(value) ? value : Array.isArray(value?.ranges) ? value.ranges : [];
      const update = (index: number, patch: Row) => onChange(ranges.map((row: Row, i: number) => i === index ? { ...row, ...patch } : row));
      return <fieldset className="cms-sub stack"><legend>بازه‌های بودجه</legend>
        {ranges.map((row: Row, index: number) => <div className="cms-grid" key={`${row.key || 'range'}-${index}`}>
          <label className="stack"><span>کلید</span><input className="input" value={row.key || ''} onChange={(e) => update(index, { key: e.target.value })} /></label>
          <label className="stack"><span>نام نمایشی</span><input className="input" value={row.label_fa || ''} onChange={(e) => update(index, { label_fa: e.target.value })} /></label>
          <label className="stack"><span>حداقل تومان</span><input className="input" type="number" min="0" value={row.min_toman ?? 0} onChange={(e) => update(index, { min_toman: Number(e.target.value) })} /></label>
          <label className="stack"><span>حداکثر تومان</span><input className="input" type="number" min="0" value={row.max_toman ?? ''} onChange={(e) => update(index, { max_toman: e.target.value === '' ? null : Number(e.target.value) })} /></label>
          <button type="button" className="btn secondary sm" onClick={() => onChange(ranges.filter((_row: Row, i: number) => i !== index))}>حذف بازه</button>
        </div>)}
        <button type="button" className="btn secondary sm" onClick={() => onChange([...ranges, { key: '', label_fa: '', min_toman: 0, max_toman: null }])}>افزودن بازه</button>
      </fieldset>;
    }
    return <label className="stack"><span>{label}</span><input className="input" type={typeof value === 'number' || settingKey === 'recommendation_limit' || settingKey === 'retake_after_days' ? 'number' : 'text'}
      value={value == null ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value)} onChange={(event) => {
        const next = event.target.value;
        onChange(event.target.type === 'number' ? (next === '' ? null : Number(next)) : next);
      }} /></label>;
  }
  if (field.kind === 'number') return <label className="stack"><span>{label}</span><input className="input" type="number" value={value ?? ''} onChange={(event) => onChange(event.target.value === '' ? null : Number(event.target.value))} /></label>;
  if (field.kind === 'textarea') return <label className="stack"><span>{label}</span><textarea className="input" rows={3} value={current} onChange={(event) => onChange(event.target.value)} /></label>;
  return <label className="stack"><span>{label}</span><input className="input" value={current} onChange={(event) => onChange(event.target.value)} placeholder={field.placeholder} /></label>;
}

function FormFields({ fields, value, setValue, sources, schemaFields = [], editing = false }: {
  fields: FieldDef[]; value: Row; setValue: (key: string, value: any) => void; sources: Sources; schemaFields?: Row[]; editing?: boolean;
}) {
  const visible = fields.filter((field) => !(editing && field.createOnly));
  return <div className="cms-grid">{visible.map((field) => <div className="stack" key={field.key}>
    <FieldInput field={field} value={value[field.key] ?? initialValue(field)} onChange={(next) => setValue(field.key, next)} sources={sources} schemaFields={schemaFields} settingKey={String(value.key || '')} />
  </div>)}</div>;
}

function recordLabel(row: Row, idKey: string): string {
  return String(row.label_fa || row.title_fa || row.key || row.code || row.name_fa || `${idKey}: ${row[idKey]}`);
}

export function TasteBuilderResourceManager({ config }: { config: ResourceConfig }) {
  const resource = config.path.split('/').pop() || '';
  const fields = useMemo(() => fieldsFor(resource), [resource]);
  const [rows, setRows] = useState<Row[]>([]);
  const [sources, setSources] = useState<Sources>({ interfaces: [], values: [], slots: [], dimensions: [], tests: [], productTypes: [], products: [], tagMaps: [] });
  const [schemaFields, setSchemaFields] = useState<Row[]>([]);
  const [selected, setSelected] = useState<Row | null>(null);
  const [form, setForm] = useState<Row>({});
  const [raw, setRaw] = useState('{}');
  const [advanced, setAdvanced] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  const load = useCallback(async () => {
    setLoading(true); setMessage('');
    try {
      const result = await api<Row[]>(config.path);
      setRows(Array.isArray(result) ? result : []);
    } catch (error) { setMessage(error instanceof Error ? error.message : 'دریافت اطلاعات انجام نشد.'); }
    finally { setLoading(false); }
  }, [config.path]);
  useEffect(() => { void load(); void loadSources().then(setSources); }, [load]);
  useEffect(() => {
    if (resource !== 'tag-maps' || !form.product_type_key) { setSchemaFields([]); return; }
    let active = true;
    api<Row[]>(`/catalog/spec-schema?product_type=${encodeURIComponent(String(form.product_type_key))}`, { auth: false })
      .then((result) => { if (active) setSchemaFields(Array.isArray(result) ? result : []); })
      .catch(() => { if (active) setSchemaFields([]); });
    return () => { active = false; };
  }, [resource, form.product_type_key]);

  function startNew() {
    const next = Object.fromEntries(fields.map((field) => [field.key, initialValue(field)]));
    if (resource === 'settings') next.value = [];
    setSelected(null); setForm(next); setRaw(JSON.stringify(next, null, 2)); setAdvanced(false); setMessage('فرم آماده است؛ مقدارها را وارد کنید.');
  }
  function select(row: Row) {
    setSelected(row); setForm({ ...row }); setRaw(JSON.stringify(row, null, 2)); setAdvanced(false); setMessage('');
  }

  async function save() {
    setBusy(true); setMessage('');
    try {
      const body: Row = advanced ? JSON.parse(raw) : { ...form };
      if (!body || Array.isArray(body) || typeof body !== 'object') throw new Error('بدنه باید یک شیء معتبر باشد.');
      if (selected) for (const key of config.readOnlyFields || []) delete body[key];
      const identifier = selected?.[config.idKey];
      const path = selected ? `${config.path}/${encodeURIComponent(String(identifier))}` : config.path;
      const result = await api<Row>(path, { method: selected ? 'PATCH' : 'POST', body: JSON.stringify(body) });
      setSelected(result); setForm({ ...result }); setRaw(JSON.stringify(result, null, 2)); setAdvanced(false);
      setMessage(selected ? 'تغییر ذخیره شد.' : 'رکورد ساخته شد.'); await load();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد.'); }
    finally { setBusy(false); }
  }
  async function remove() {
    const isTasteTest = config.path === '/catalog/admin/taste/tests';
    const confirmText = isTasteTest
      ? 'این تست غیرفعال شود؟ نتایج و پاسخ‌های قبلی نگه داشته می‌شوند.'
      : 'این رکورد حذف شود؟';
    if (!selected || config.canDelete === false || !window.confirm(confirmText)) return;
    setBusy(true); setMessage('');
    try {
      const result = await api<{ disabled?: boolean }>(`${config.path}/${encodeURIComponent(String(selected[config.idKey]))}`, { method: 'DELETE' });
      setSelected(null); setForm({});
      setMessage(result.disabled ? 'تست غیرفعال شد و پاسخ‌های قبلی حفظ شدند.' : 'رکورد حذف شد.');
      await load();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'حذف انجام نشد.'); }
    finally { setBusy(false); }
  }
  const setField = (key: string, value: any) => setForm((current) => ({ ...current, [key]: value }));

  return <section className="stack">
    <h2>{config.title}</h2>
    <p className="muted">کلیدها و شناسه‌های مرتبط از فهرست داده‌های ثبت‌شده انتخاب می‌شوند؛ هیچ دادهٔ نمونه‌ای ساخته نشده است.</p>
    <div className="row" style={{ flexWrap: 'wrap' }}>
      <button type="button" className="btn sm" onClick={startNew}>رکورد جدید</button>
      <button type="button" className="btn secondary sm" onClick={() => void load()} disabled={loading}>تازه‌سازی</button>
    </div>
    <div className="taste-admin-list" aria-label={`فهرست ${config.title}`}>
      {loading ? <p role="status">در حال بارگذاری…</p> : rows.length ? rows.map((row) => <button type="button" key={String(row[config.idKey])}
        className={`btn sm secondary ${selected?.[config.idKey] === row[config.idKey] ? 'active' : ''}`} onClick={() => select(row)}>
        {recordLabel(row, config.idKey)} · {config.idKey}: {String(row[config.idKey])}
      </button>) : <p className="muted">رکوردی ثبت نشده است.</p>}
    </div>
    {fields.length > 0 ? <FormFields fields={fields} value={form} setValue={setField} sources={sources} schemaFields={schemaFields} editing={!!selected} /> : <p className="muted">برای این نوع رکورد فرم تعریف نشده است.</p>}
    <details className="cms-sub" onToggle={(event) => {
      if ((event.currentTarget as HTMLDetailsElement).open && !advanced) setRaw(JSON.stringify(form, null, 2));
      setAdvanced((event.currentTarget as HTMLDetailsElement).open);
    }}>
      <summary>حالت پیشرفته: JSON خام</summary>
      <textarea className="input" aria-label={`${config.title} به‌صورت JSON پیشرفته`} dir="ltr" rows={12}
        style={{ fontFamily: 'ui-monospace,monospace', fontSize: 12 }} value={raw} onChange={(event) => setRaw(event.target.value)} />
    </details>
    <div className="row" style={{ flexWrap: 'wrap' }}>
      <button type="button" className="btn sm" disabled={busy || fields.length === 0} onClick={() => void save()}>{busy ? 'در حال ذخیره…' : selected ? 'ذخیرهٔ تغییر' : 'ایجاد'}</button>
      {config.canDelete !== false && selected && <button type="button" className="btn secondary sm" disabled={busy} onClick={() => void remove()}>حذف</button>}
    </div>
    {message && <p className="muted" role="status">{message}</p>}
  </section>;
}

function QuestionOptionForm({ kind, row, setRow, sources, question, budgetRanges }: {
  kind: 'questions' | 'options'; row: Row; setRow: (next: Row) => void; sources: Sources;
  question?: Row; budgetRanges: Choice[];
}) {
  const optionValueField: FieldDef = question?.dimension_key === 'budget'
    ? { key: 'value', label: 'بازهٔ بودجه', kind: 'select', options: budgetRanges, createOnly: true }
    : { key: 'value', label: 'کلید گزینه', kind: 'text', createOnly: true };
  const fields: FieldDef[] = kind === 'questions' ? [
    { key: 'key', label: 'کلید پرسش', kind: 'text', createOnly: true },
    { key: 'dimension_key', label: 'بُعد', kind: 'select', source: 'dimensions' },
    { key: 'label_fa', label: 'متن پرسش', kind: 'text' },
    { key: 'answer_kind', label: 'نوع پاسخ', kind: 'select', options: staticChoices.answerKind },
    { key: 'skip_if_answered', label: 'در صورت پاسخ قبلی رد شود', kind: 'boolean' },
    { key: 'allow_unsure', label: 'گزینهٔ مطمئن نیستم داشته باشد', kind: 'boolean' },
    { key: 'help_fa', label: 'راهنمای پرسش', kind: 'textarea' },
    { key: 'is_active', label: 'فعال', kind: 'boolean' }, { key: 'sort_order', label: 'ترتیب نمایش', kind: 'number' },
  ] : [
    optionValueField,
    { key: 'label_fa', label: 'متن گزینه', kind: 'text' },
    { key: 'is_active', label: 'فعال', kind: 'boolean' }, { key: 'sort_order', label: 'ترتیب نمایش', kind: 'number' },
  ];
  const setField = (key: string, value: any) => setRow({ ...row, [key]: value });
  const tagKeys = sourceChoices('tagKeys', sources, []);
  return <div className="stack">
    <FormFields fields={fields} value={row} setValue={setField} sources={sources} editing={!!row.id} />
    {kind === 'options' && <fieldset className="cms-sub stack"><legend>اثرهای گزینه</legend>
      {(Array.isArray(row.effects) ? row.effects : []).map((effect: Row, index: number) => <div className="cms-grid" key={`${effect.dimension_key || 'effect'}-${index}`}>
        <FieldInput field={{ key: 'dimension_key', label: 'بُعد', kind: 'select', source: 'dimensions' }} value={effect.dimension_key}
          onChange={(next) => setField('effects', row.effects.map((item: Row, i: number) => i === index ? { ...item, dimension_key: next } : item))} sources={sources} schemaFields={[]} />
        <FieldInput field={{ key: 'tag_key', label: 'کلید برچسب', kind: 'choiceOrText', options: tagKeys }} value={effect.tag_key}
          onChange={(next) => setField('effects', row.effects.map((item: Row, i: number) => i === index ? { ...item, tag_key: next } : item))} sources={sources} schemaFields={[]} />
        <FieldInput field={{ key: 'mode', label: 'نوع اثر', kind: 'select', options: staticChoices.effectMode }} value={effect.mode}
          onChange={(next) => setField('effects', row.effects.map((item: Row, i: number) => i === index ? { ...item, mode: next } : item))} sources={sources} schemaFields={[]} />
        <FieldInput field={{ key: 'reason_fa', label: 'توضیح', kind: 'text' }} value={effect.reason_fa}
          onChange={(next) => setField('effects', row.effects.map((item: Row, i: number) => i === index ? { ...item, reason_fa: next } : item))} sources={sources} schemaFields={[]} />
        <button type="button" className="btn secondary sm" onClick={() => setField('effects', row.effects.filter((_item: Row, i: number) => i !== index))}>حذف اثر</button>
      </div>)}
      <button type="button" className="btn secondary sm" onClick={() => setField('effects', [...(row.effects || []), { dimension_key: '', tag_key: '', mode: 'soft', reason_fa: '' }])}>افزودن اثر</button>
    </fieldset>}
  </div>;
}

export function TasteBuilderNestedManager({ kind }: { kind: 'questions' | 'options' }) {
  const [tests, setTests] = useState<Row[]>([]);
  const [sources, setSources] = useState<Sources>({ interfaces: [], values: [], slots: [], dimensions: [], tests: [], productTypes: [], products: [], tagMaps: [] });
  const [budgetRanges, setBudgetRanges] = useState<Choice[]>([]);
  const [budgetRangesReady, setBudgetRangesReady] = useState(false);
  const [testKey, setTestKey] = useState('');
  const [detail, setDetail] = useState<Row | null>(null);
  const [questionId, setQuestionId] = useState('');
  const [recordId, setRecordId] = useState<number | null>(null);
  const [form, setForm] = useState<Row>({});
  const [raw, setRaw] = useState('{}');
  const [advanced, setAdvanced] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const title = kind === 'questions' ? 'پرسش‌ها' : 'گزینه‌های پاسخ';

  useEffect(() => { void loadSources().then(setSources); }, []);
  useEffect(() => {
    if (kind !== 'options') return;
    let active = true;
    setBudgetRanges([]);
    setBudgetRangesReady(false);
    api<Row[]>('/catalog/admin/taste/settings').then((rows) => {
      const setting = (Array.isArray(rows) ? rows : []).find((row) => row.key === 'budget_ranges');
      const value = setting?.is_active === true ? setting.value : null;
      const ranges = Array.isArray(value) ? value : Array.isArray(value?.ranges) ? value.ranges : [];
      const choices = ranges.filter((range: Row) => range.key != null && String(range.key).trim() !== '')
        .map((range: Row) => ({ value: String(range.key), label: String(range.label_fa || range.key) }));
      if (active) {
        setBudgetRanges(choices);
        setBudgetRangesReady(choices.length > 0);
      }
    }).catch(() => {
      if (active) { setBudgetRanges([]); setBudgetRangesReady(false); }
    });
    return () => { active = false; };
  }, [kind]);
  useEffect(() => {
    api<Row[]>('/catalog/admin/taste/tests').then((items) => {
      const next = Array.isArray(items) ? items : [];
      setTests(next); setTestKey((current) => current || next[0]?.key || '');
    }).catch((error) => setMessage(error instanceof Error ? error.message : 'دریافت تست‌ها انجام نشد.'));
  }, []);
  const loadDetail = useCallback(async (key = testKey) => {
    if (!key) { setDetail(null); return; }
    try { setDetail(await api<Row>(`/catalog/admin/taste/tests/${encodeURIComponent(key)}`)); setMessage(''); }
    catch (error) { setMessage(error instanceof Error ? error.message : 'دریافت جزئیات تست انجام نشد.'); }
  }, [testKey]);
  useEffect(() => { void loadDetail(testKey); setRecordId(null); setForm({}); setRaw('{}'); }, [loadDetail, testKey]);
  const questions: Row[] = detail?.questions || [];
  const question = questions.find((item) => String(item.id) === questionId) || questions[0];
  const records: Row[] = kind === 'questions' ? questions : question?.options || [];
  const tagKeys = sourceChoices('tagKeys', sources, []);

  function startNew() {
    const base = kind === 'questions'
      ? { key: '', dimension_key: '', label_fa: '', answer_kind: 'single', skip_if_answered: false, allow_unsure: true, help_fa: '', branch: {}, is_active: true, sort_order: 0 }
      : { value: '', label_fa: '', effects: [], is_active: true, sort_order: 0 };
    setRecordId(null); setForm(base); setRaw(JSON.stringify(base, null, 2)); setAdvanced(false); setMessage('فرم آماده است.');
  }
  function select(row: Row) { setRecordId(row.id); setForm({ ...row }); setRaw(JSON.stringify(row, null, 2)); setAdvanced(false); setMessage(''); }
  async function save() {
    if (!testKey) { setMessage('ابتدا تست را انتخاب کنید.'); return; }
    if (kind === 'options' && !question) { setMessage('ابتدا پرسشی بسازید یا انتخاب کنید.'); return; }
    setBusy(true); setMessage('');
    try {
      const body: Row = advanced ? JSON.parse(raw) : { ...form };
      if (!body || Array.isArray(body) || typeof body !== 'object') throw new Error('بدنه باید یک شیء معتبر باشد.');
      let path: string;
      if (kind === 'questions') {
        delete body.id; delete body.test_key; delete body.options;
        path = recordId ? `/catalog/admin/taste/questions/${recordId}` : `/catalog/admin/taste/tests/${encodeURIComponent(testKey)}/questions`;
      } else {
        delete body.id;
        if (recordId) delete body.value;
        path = recordId ? `/catalog/admin/taste/options/${recordId}` : `/catalog/admin/taste/questions/${question.id}/options`;
      }
      const saved = await api<Row>(path, { method: recordId ? 'PATCH' : 'POST', body: JSON.stringify(body) });
      setRecordId(saved.id); setForm({ ...saved }); setRaw(JSON.stringify(saved, null, 2)); setAdvanced(false);
      setMessage(recordId ? 'تغییر ذخیره شد.' : 'رکورد ساخته شد.'); await loadDetail();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد.'); }
    finally { setBusy(false); }
  }
  async function remove() {
    if (recordId === null || !window.confirm('این مورد حذف شود؟')) return;
    setBusy(true); setMessage('');
    try {
      const path = kind === 'questions' ? `/catalog/admin/taste/questions/${recordId}` : `/catalog/admin/taste/options/${recordId}`;
      await api(path, { method: 'DELETE' }); setRecordId(null); setForm({}); setMessage('حذف شد.'); await loadDetail();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'حذف انجام نشد.'); }
    finally { setBusy(false); }
  }
  const setFormRow = (next: Row) => setForm(next);

  return <section className="stack">
    <h2>{title}</h2>
    <label className="stack"><span>تست</span><select className="input" value={testKey} onChange={(event) => { setTestKey(event.target.value); setQuestionId(''); }}>
      <option value="">انتخاب تست</option>{tests.map((test) => <option key={test.key} value={test.key}>{test.title_fa} ({test.key})</option>)}
    </select></label>
    {kind === 'options' && <label className="stack"><span>پرسش</span><select className="input" value={question?.id ?? ''} onChange={(event) => { setQuestionId(event.target.value); setRecordId(null); setForm({}); }}>
      <option value="">انتخاب پرسش</option>{questions.map((row) => <option key={row.id} value={row.id}>{row.label_fa} ({row.key})</option>)}
    </select></label>}
    <div className="taste-admin-list">{records.map((row) => <button type="button" key={row.id} className={`btn sm secondary ${recordId === row.id ? 'active' : ''}`} onClick={() => select(row)}>
      {row.label_fa || row.key || row.value} · {row.id}
    </button>)}{!records.length && <p className="muted">داده‌ای برای نمایش نیست.</p>}</div>
    {kind === 'options' && question?.dimension_key === 'budget' && !budgetRangesReady && <p className="muted">تنظیم فعال «بازه‌های بودجه» پیدا نشد یا بازهٔ معتبری ندارد؛ ابتدا آن را در تنظیمات تعریف و فعال کنید.</p>}
    {kind === 'questions' && recordId !== null && form.dimension_key === 'budget' && <p className="muted">برای تغییر بُعد به بودجه، بازه‌های بودجه باید فعال باشند و گزینه‌های فعال با آن‌ها مطابقت داشته باشند؛ گزینه‌های نامعتبر را در بخش گزینه‌ها غیرفعال یا حذف کنید.</p>}
    {form && Object.keys(form).length > 0 && <QuestionOptionForm kind={kind} row={form} setRow={setFormRow} sources={sources} question={question} budgetRanges={budgetRanges} />}
    {kind === 'questions' && <details className="cms-sub" onToggle={(event) => {
      if ((event.currentTarget as HTMLDetailsElement).open && !advanced) setRaw(JSON.stringify(form, null, 2));
      setAdvanced((event.currentTarget as HTMLDetailsElement).open);
    }}><summary>حالت پیشرفته: branch_json و JSON خام</summary><textarea className="input" dir="ltr" rows={10} value={raw} onChange={(event) => setRaw(event.target.value)} /></details>}
    {kind === 'options' && <details className="cms-sub" onToggle={(event) => {
      if ((event.currentTarget as HTMLDetailsElement).open && !advanced) setRaw(JSON.stringify(form, null, 2));
      setAdvanced((event.currentTarget as HTMLDetailsElement).open);
    }}><summary>حالت پیشرفته: JSON خام</summary><textarea className="input" dir="ltr" rows={10} value={raw} onChange={(event) => setRaw(event.target.value)} /></details>}
    <div className="row" style={{ flexWrap: 'wrap' }}>
      <button type="button" className="btn sm" disabled={busy || !testKey || (kind === 'options' && !question) || (kind === 'options' && question?.dimension_key === 'budget' && recordId === null && !budgetRangesReady)} onClick={() => void save()}>{busy ? 'در حال ذخیره…' : recordId ? 'ذخیرهٔ تغییر' : 'ایجاد'}</button>
      {recordId !== null && <button type="button" className="btn secondary sm" disabled={busy} onClick={() => void remove()}>حذف</button>}
      <button type="button" className="btn secondary sm" onClick={startNew}>رکورد جدید</button>
      <button type="button" className="btn secondary sm" disabled={busy || !testKey} onClick={() => void loadDetail()}>تازه‌سازی</button>
    </div>
    {message && <p className="muted" role="status">{message}</p>}
  </section>;
}
