'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Row = Record<string, any>;
type ResourceConfig = {
  title: string; path: string; idKey: string; canDelete?: boolean; readOnlyFields?: string[];
};

const resources: Record<string, ResourceConfig> = {
  slots: { title: 'اسلات‌ها', path: '/catalog/admin/hookah-builder/slots', idKey: 'id' },
  interfaces: { title: 'رابط‌ها', path: '/catalog/admin/hookah-builder/interfaces', idKey: 'id' },
  values: { title: 'مقدارهای رابط', path: '/catalog/admin/hookah-builder/values', idKey: 'id' },
  rules: { title: 'قوانین سازگاری', path: '/catalog/admin/hookah-builder/rules', idKey: 'id' },
  overrides: { title: 'استثناهای سازگاری', path: '/catalog/admin/hookah-builder/overrides', idKey: 'id' },
  sets: { title: 'ست‌های آماده', path: '/catalog/admin/hookah-builder/sets', idKey: 'id', canDelete: false,
    readOnlyFields: ['share_code', 'source', 'price_snapshot_toman', 'slots_out', 'created_at'] },
  dimensions: { title: 'ابعاد طعم', path: '/catalog/admin/taste/dimensions', idKey: 'id' },
  tagMaps: { title: 'نگاشت مشخصات به برچسب', path: '/catalog/admin/taste/tag-maps', idKey: 'id' },
  productTags: { title: 'برچسب‌های کالا', path: '/catalog/admin/taste/product-tags', idKey: 'id' },
  typeRules: { title: 'قوانین نوع تست', path: '/catalog/admin/taste/type-rules', idKey: 'id' },
  tasteSettings: { title: 'تنظیمات طعم‌شناسی', path: '/catalog/admin/taste/settings', idKey: 'key' },
  tests: { title: 'تعریف تست‌ها', path: '/catalog/admin/taste/tests', idKey: 'key', readOnlyFields: ['id', 'key', 'questions'] },
};

const screens = [
  { key: 'slots', label: 'اسلات‌ها', group: 'ست‌ساز' },
  { key: 'interfaces', label: 'رابط‌ها', group: 'ست‌ساز' },
  { key: 'values', label: 'مقدار رابط', group: 'ست‌ساز' },
  { key: 'rules', label: 'قوانین', group: 'ست‌ساز' },
  { key: 'overrides', label: 'استثناها', group: 'ست‌ساز' },
  { key: 'builderCoverage', label: 'پوشش داده', group: 'ست‌ساز' },
  { key: 'pairTest', label: 'جعبهٔ آزمایش', group: 'ست‌ساز' },
  { key: 'sets', label: 'ست‌های آماده', group: 'ست‌ساز' },
  { key: 'builderSettings', label: 'سیاست انتشار', group: 'ست‌ساز' },
  { key: 'tests', label: 'تست‌ها', group: 'طعم‌شناسی' },
  { key: 'questions', label: 'پرسش‌ها', group: 'طعم‌شناسی' },
  { key: 'options', label: 'گزینه‌ها', group: 'طعم‌شناسی' },
  { key: 'dimensions', label: 'ابعاد', group: 'طعم‌شناسی' },
  { key: 'tagMaps', label: 'نگاشت برچسب', group: 'طعم‌شناسی' },
  { key: 'productTags', label: 'برچسب کالا', group: 'طعم‌شناسی' },
  { key: 'typeRules', label: 'قواعد نوع', group: 'طعم‌شناسی' },
  { key: 'tasteSettings', label: 'تنظیمات', group: 'طعم‌شناسی' },
  { key: 'tasteCoverage', label: 'پوشش برچسب', group: 'طعم‌شناسی' },
  { key: 'preview', label: 'پیش‌نمایش نتیجه', group: 'گزارش‌ها' },
  { key: 'events', label: 'رویدادها', group: 'گزارش‌ها' },
];

function displayLabel(row: Row, idKey: string) {
  return String(row.label_fa || row.title_fa || row.key || row.code || row.name_fa || `${idKey}: ${row[idKey]}`);
}

function JsonResourceManager({ config }: { config: ResourceConfig }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [selected, setSelected] = useState<Row | null>(null);
  const [raw, setRaw] = useState('{}');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setMessage('');
    try {
      const result = await api<Row[]>(config.path);
      setRows(Array.isArray(result) ? result : []);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'دریافت اطلاعات انجام نشد.');
    } finally { setLoading(false); }
  }, [config.path]);
  useEffect(() => { void load(); }, [load]);

  function startNew() { setSelected(null); setRaw('{}'); setMessage('ساختار خالی آماده است؛ دادهٔ واقعی را وارد کنید.'); }
  function select(row: Row) { setSelected(row); setRaw(JSON.stringify(row, null, 2)); setMessage(''); }

  async function save() {
    setBusy(true); setMessage('');
    try {
      const body = JSON.parse(raw);
      if (!body || Array.isArray(body) || typeof body !== 'object') throw new Error('بدنه باید یک شیء JSON باشد.');
      if (selected) for (const key of config.readOnlyFields || []) delete body[key];
      const identifier = selected?.[config.idKey];
      const path = selected ? `${config.path}/${encodeURIComponent(String(identifier))}` : config.path;
      const result = await api<Row>(path, { method: selected ? 'PATCH' : 'POST', body: JSON.stringify(body) });
      setSelected(result);
      setRaw(JSON.stringify(result, null, 2));
      setMessage(selected ? 'تغییر ذخیره شد.' : 'رکورد ساخته شد.');
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد.');
    } finally { setBusy(false); }
  }

  async function remove() {
    if (!selected || config.canDelete === false || !window.confirm('این رکورد حذف شود؟ این کار ممکن است داده‌های وابسته را هم پاک کند.')) return;
    setBusy(true); setMessage('');
    try {
      await api(`${config.path}/${encodeURIComponent(String(selected[config.idKey]))}`, { method: 'DELETE' });
      setSelected(null); setRaw('{}'); setMessage('رکورد حذف شد.'); await load();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'حذف انجام نشد.'); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <h2>{config.title}</h2>
    <p className="muted">اطلاعات از کاتالوگ خوانده می‌شود؛ هیچ محصول نمونه‌ای ساخته نشده است.</p>
    <div className="row" style={{ flexWrap: 'wrap' }}>
      <button type="button" className="btn sm" onClick={startNew}>رکورد جدید</button>
      <button type="button" className="btn secondary sm" onClick={() => void load()} disabled={loading}>تازه‌سازی</button>
    </div>
    <div className="taste-admin-list" aria-label={`فهرست ${config.title}`}>
      {loading ? <p role="status">در حال بارگذاری…</p> : rows.length ? rows.map((row) => (
        <button type="button" key={String(row[config.idKey])} className={`btn sm secondary ${selected?.[config.idKey] === row[config.idKey] ? 'active' : ''}`}
          onClick={() => select(row)}>
          {displayLabel(row, config.idKey)} · {config.idKey}: {String(row[config.idKey])}
        </button>
      )) : <p className="muted">رکوردی ثبت نشده است.</p>}
    </div>
    <label className="stack" style={{ gap: 6 }}>
      <span>{selected ? 'ویرایش رکورد' : 'ساخت رکورد'} به‌صورت JSON</span>
      <textarea className="input" aria-label={`${config.title} به‌صورت JSON`} dir="ltr" rows={14}
        style={{ fontFamily: 'ui-monospace,monospace', fontSize: 12 }} value={raw} onChange={(event) => setRaw(event.target.value)} />
    </label>
    <div className="row" style={{ flexWrap: 'wrap' }}>
      <button type="button" className="btn sm" disabled={busy} onClick={() => void save()}>{busy ? 'در حال ذخیره…' : selected ? 'ذخیرهٔ تغییر' : 'ایجاد'}</button>
      {config.canDelete !== false && selected && <button type="button" className="btn secondary sm" disabled={busy} onClick={() => void remove()}>حذف</button>}
    </div>
    {message && <p className="muted" role="status">{message}</p>}
  </section>;
}

function NestedTasteManager({ kind }: { kind: 'questions' | 'options' }) {
  const [tests, setTests] = useState<Row[]>([]);
  const [testKey, setTestKey] = useState('');
  const [detail, setDetail] = useState<Row | null>(null);
  const [questionId, setQuestionId] = useState('');
  const [recordId, setRecordId] = useState<number | null>(null);
  const [raw, setRaw] = useState('{}');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const title = kind === 'questions' ? 'پرسش‌ها' : 'گزینه‌های پاسخ';

  useEffect(() => {
    api<Row[]>('/catalog/admin/taste/tests').then((rows) => {
      const items = Array.isArray(rows) ? rows : [];
      setTests(items); setTestKey((current) => current || items[0]?.key || '');
    }).catch((error) => setMessage(error instanceof Error ? error.message : 'دریافت تست‌ها انجام نشد.'));
  }, []);

  const loadDetail = useCallback(async (key = testKey) => {
    if (!key) { setDetail(null); return; }
    try {
      const data = await api<Row>(`/catalog/admin/taste/tests/${encodeURIComponent(key)}`);
      setDetail(data); setMessage('');
      if (kind === 'options') setQuestionId((current) => current || String(data.questions?.[0]?.id || ''));
    } catch (error) { setMessage(error instanceof Error ? error.message : 'دریافت جزئیات تست انجام نشد.'); }
  }, [kind, testKey]);
  useEffect(() => { void loadDetail(testKey); setRecordId(null); setRaw('{}'); }, [loadDetail, testKey]);

  const questions: Row[] = detail?.questions || [];
  const question = questions.find((row) => String(row.id) === questionId) || questions[0];
  const records: Row[] = kind === 'questions' ? questions : question?.options || [];

  function startNew() { setRecordId(null); setRaw('{}'); setMessage('ساختار خالی آماده است؛ مقدارها را با دادهٔ واقعی تکمیل کنید.'); }
  function select(row: Row) { setRecordId(row.id); setRaw(JSON.stringify(row, null, 2)); setMessage(''); }

  async function save() {
    if (!testKey) { setMessage('ابتدا تست را انتخاب کنید.'); return; }
    if (kind === 'options' && !question) { setMessage('ابتدا پرسشی بسازید یا انتخاب کنید.'); return; }
    setBusy(true); setMessage('');
    try {
      const body: Row = JSON.parse(raw);
      if (!body || Array.isArray(body) || typeof body !== 'object') throw new Error('بدنه باید یک شیء JSON باشد.');
      let path: string;
      if (kind === 'questions') {
        delete body.id; delete body.test_key; delete body.options;
        path = recordId ? `/catalog/admin/taste/questions/${recordId}` : `/catalog/admin/taste/tests/${encodeURIComponent(testKey)}/questions`;
      } else {
        delete body.id;
        if (recordId) delete body.value;
        path = recordId ? `/catalog/admin/taste/options/${recordId}` : `/catalog/admin/taste/questions/${question.id}/options`;
      }
      const result = await api<Row>(path, { method: recordId ? 'PATCH' : 'POST', body: JSON.stringify(body) });
      setRecordId(result.id); setRaw(JSON.stringify(result, null, 2));
      setMessage(recordId ? 'تغییر ذخیره شد.' : 'رکورد ساخته شد.');
      await loadDetail();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function remove() {
    if (!recordId || !window.confirm('این مورد حذف شود؟')) return;
    setBusy(true); setMessage('');
    try {
      const path = kind === 'questions' ? `/catalog/admin/taste/questions/${recordId}` : `/catalog/admin/taste/options/${recordId}`;
      await api(path, { method: 'DELETE' });
      setRecordId(null); setRaw('{}'); setMessage('حذف شد.'); await loadDetail();
    } catch (error) { setMessage(error instanceof Error ? error.message : 'حذف انجام نشد.'); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <h2>{title}</h2>
    <label className="stack" style={{ gap: 6 }}>
      <span>تست</span>
      <select className="input" value={testKey} onChange={(event) => { setTestKey(event.target.value); setQuestionId(''); }}>
        <option value="">انتخاب تست</option>{tests.map((test) => <option key={test.key} value={test.key}>{test.title_fa} ({test.key})</option>)}
      </select>
    </label>
    {kind === 'options' && <label className="stack" style={{ gap: 6 }}>
      <span>پرسش</span>
      <select className="input" value={question?.id ?? ''} onChange={(event) => { setQuestionId(event.target.value); setRecordId(null); setRaw('{}'); }}>
        <option value="">انتخاب پرسش</option>{questions.map((row) => <option key={row.id} value={row.id}>{row.label_fa} ({row.key})</option>)}
      </select>
    </label>}
    <div className="taste-admin-list">
      {records.map((row) => <button type="button" className={`btn sm secondary ${recordId === row.id ? 'active' : ''}`} key={row.id} onClick={() => select(row)}>
        {row.label_fa || row.key || row.value} · {row.id}
      </button>)}
      {!records.length && <p className="muted">داده‌ای برای نمایش نیست.</p>}
    </div>
    <p className="muted">فیلدهای اصلی: {kind === 'questions' ? 'key, dimension_key, label_fa, answer_kind, allow_unsure, help_fa, branch, is_active, sort_order' : 'value, label_fa, effects, is_active, sort_order. مقدار value پس از ایجاد تغییر نمی‌کند.'}</p>
    <label className="stack" style={{ gap: 6 }}>
      <span>{recordId ? 'ویرایش' : 'ساخت'} به‌صورت JSON</span>
      <textarea className="input" aria-label={`${title} به‌صورت JSON`} dir="ltr" rows={14} style={{ fontFamily: 'ui-monospace,monospace', fontSize: 12 }} value={raw} onChange={(event) => setRaw(event.target.value)} />
    </label>
    <div className="row" style={{ flexWrap: 'wrap' }}>
      <button type="button" className="btn sm" disabled={busy} onClick={() => void save()}>{busy ? 'در حال ذخیره…' : recordId ? 'ذخیرهٔ تغییر' : 'ایجاد'}</button>
      {recordId !== null && <button type="button" className="btn secondary sm" disabled={busy} onClick={() => void remove()}>حذف</button>}
      <button type="button" className="btn secondary sm" onClick={startNew}>رکورد جدید</button>
      <button type="button" className="btn secondary sm" disabled={busy || !testKey} onClick={() => void loadDetail()}>تازه‌سازی</button>
    </div>
    {message && <p className="muted" role="status">{message}</p>}
  </section>;
}

function CoveragePanel({ kind }: { kind: 'builder' | 'taste' }) {
  const [data, setData] = useState<Row | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    setError('');
    try { setData(await api<Row>(`/catalog/admin/${kind === 'builder' ? 'hookah-builder' : 'taste'}/coverage`)); }
    catch (e) { setError(e instanceof Error ? e.message : 'دریافت گزارش انجام نشد.'); }
  }, [kind]);
  useEffect(() => { void load(); }, [load]);
  const rows: Row[] = kind === 'builder' ? data?.slots || [] : data?.product_types || [];
  return <section className="stack">
    <h2>{kind === 'builder' ? 'پوشش مشخصات اسلات‌ها' : 'پوشش برچسب محصولات'}</h2>
    <button type="button" className="btn secondary sm" onClick={() => void load()}>تازه‌سازی گزارش</button>
    {error && <p role="alert" className="taste-admin-error">{error}</p>}
    {!data && !error && <p className="muted" role="status">در حال دریافت گزارش…</p>}
    {rows.map((row, index) => <article className="card stack" key={String(row.slot_id || row.product_type_key || index)}>
      <h3>{row.label_fa || row.product_type_key || row.slot_key}</h3>
      <p className="muted">پوشش: {row.coverage_percent == null ? 'نامشخص' : `${row.coverage_percent}٪`} · کامل/برچسب‌دار: {row.products_complete ?? row.tagged_products ?? 0} · نیازمند تکمیل: {row.products_missing ?? row.products_missing_tags ?? 0}</p>
      {row.active_products !== undefined && <p>کالای فعال: {row.active_products} · نوع‌های تست: {(row.test_type_keys || []).join('، ') || 'نگاشت نشده'}</p>}
      {Array.isArray(row.required_interface_keys) && <p>رابط‌های لازم: {row.required_interface_keys.join('، ') || 'ندارد'}</p>}
      {Array.isArray(row.dimensions) && <details><summary>پوشش بُعدها</summary><ul>
        {row.dimensions.map((dimension: Row) => <li key={dimension.dimension_key}>{dimension.dimension_key}: {dimension.products_tagged} کالا ({dimension.coverage_percent == null ? 'نامشخص' : `${dimension.coverage_percent}٪`})</li>)}
      </ul></details>}
      {row.missing_products?.length > 0 && <details><summary>کالاهای ناقص ({row.missing_products.length})</summary><ul>
        {row.missing_products.map((product: Row) => <li key={product.id}>{product.name_fa} ({product.sku || product.id}): {(product.missing_interfaces || []).join('، ')}</li>)}
      </ul></details>}
      {row.missing_dimensions?.length > 0 && <p>ابعاد بدون برچسب کافی: {row.missing_dimensions.join('، ')}</p>}
    </article>)}
    {data && !rows.length && <p className="muted">هنوز ردیفی برای گزارش وجود ندارد.</p>}
  </section>;
}

function BuilderTools({ screen }: { screen: 'pairTest' | 'builderSettings' }) {
  const [settings, setSettings] = useState<Row | null>(null);
  const [productA, setProductA] = useState('');
  const [productB, setProductB] = useState('');
  const [result, setResult] = useState<Row | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const loadSettings = useCallback(async () => {
    try { setSettings(await api<Row>('/catalog/admin/hookah-builder/settings')); }
    catch (e) { setMessage(e instanceof Error ? e.message : 'دریافت تنظیمات انجام نشد.'); }
  }, []);
  useEffect(() => { if (screen === 'builderSettings') void loadSettings(); }, [loadSettings, screen]);
  async function saveSettings() {
    if (!settings) return;
    setBusy(true); setMessage('');
    try { setSettings(await api<Row>('/catalog/admin/hookah-builder/settings', { method: 'PATCH', body: JSON.stringify(settings) })); setMessage('سیاست انتشار ذخیره شد.'); }
    catch (e) { setMessage(e instanceof Error ? e.message : 'ذخیره انجام نشد.'); }
    finally { setBusy(false); }
  }
  async function pairTest() {
    setBusy(true); setResult(null); setMessage('');
    try { setResult(await api<Row>('/catalog/admin/hookah-builder/pair-test', { method: 'POST', body: JSON.stringify({ product_a_id: Number(productA), product_b_id: Number(productB) }) })); }
    catch (e) { setMessage(e instanceof Error ? e.message : 'آزمایش سازگاری انجام نشد.'); }
    finally { setBusy(false); }
  }
  return <div className="stack">
    {screen === 'builderSettings' && <section className="card stack">
      <h2>سیاست انتشار ست آماده</h2>
      {settings ? <>
        <label className="stack"><span>رفتار با سازگاری نامشخص</span><select className="input" value={settings.unknown_policy || ''} onChange={(e) => setSettings({ ...settings, unknown_policy: e.target.value })}>
          <option value="">انتخاب سیاست</option><option value="block">مسدودکردن</option><option value="allow_with_warning">اجازه با هشدار</option>
        </select></label>
        <label className="stack"><span>حداقل پوشش لازم برای انتشار (%)</span><input className="input" type="number" min="0" max="100" value={settings.min_slot_coverage_for_publish} onChange={(e) => { if (e.target.value !== '') setSettings({ ...settings, min_slot_coverage_for_publish: Number(e.target.value) }); }} /></label>
        <button type="button" className="btn sm" disabled={busy} onClick={() => void saveSettings()}>ذخیرهٔ تنظیمات</button>
      </> : <p className="muted">در حال بارگذاری تنظیمات…</p>}
    </section>}
    {screen === 'pairTest' && <section className="card stack">
      <h2>آزمایش سازگاری دو کالا</h2>
      <p className="muted">شناسهٔ دو کالای واقعی را وارد کنید؛ نتیجه فقط محاسبه می‌شود و تغییری در کاتالوگ نمی‌دهد.</p>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <label className="stack"><span>شناسهٔ کالای اول</span><input className="input" inputMode="numeric" value={productA} onChange={(e) => setProductA(e.target.value)} /></label>
        <label className="stack"><span>شناسهٔ کالای دوم</span><input className="input" inputMode="numeric" value={productB} onChange={(e) => setProductB(e.target.value)} /></label>
        <button type="button" className="btn sm" disabled={busy || !productA || !productB} onClick={() => void pairTest()}>آزمایش</button>
      </div>
      {result && <pre className="taste-admin-output" dir="ltr">{JSON.stringify(result, null, 2)}</pre>}
    </section>}
    {message && <p role="status" className="muted">{message}</p>}
  </div>;
}

function TastePreview() {
  const [tests, setTests] = useState<Row[]>([]);
  const [testKey, setTestKey] = useState('');
  const [answers, setAnswers] = useState('{}');
  const [result, setResult] = useState<Row | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<Row[]>('/catalog/admin/taste/tests').then((rows) => { const items = Array.isArray(rows) ? rows : []; setTests(items); setTestKey(items[0]?.key || ''); })
      .catch((e) => setMessage(e instanceof Error ? e.message : 'دریافت تست‌ها انجام نشد.'));
  }, []);
  async function preview() {
    setBusy(true); setMessage(''); setResult(null);
    try {
      const answerMap = JSON.parse(answers);
      if (!answerMap || Array.isArray(answerMap) || typeof answerMap !== 'object') throw new Error('پاسخ‌ها باید یک شیء JSON باشند.');
      setResult(await api<Row>(`/catalog/admin/taste/preview/${encodeURIComponent(testKey)}`, { method: 'POST', body: JSON.stringify({ answers: answerMap }) }));
    } catch (e) { setMessage(e instanceof Error ? e.message : 'پیش‌نمایش انجام نشد.'); }
    finally { setBusy(false); }
  }
  return <section className="stack">
    <h2>پیش‌نمایش نتیجه بدون ذخیره</h2>
    <p className="muted">پاسخ‌ها فقط برای محاسبه فرستاده می‌شوند و در نتایج مشتری ثبت نمی‌شوند. از کلیدهای پرسش و گزینه‌های تعریف‌شده استفاده کنید.</p>
    <label className="stack"><span>تست</span><select className="input" value={testKey} onChange={(e) => setTestKey(e.target.value)}>
      <option value="">انتخاب تست</option>{tests.map((test) => <option key={test.key} value={test.key}>{test.title_fa} ({test.key})</option>)}
    </select></label>
    <label className="stack"><span>نگاشت کلید پرسش به پاسخ</span><textarea className="input" aria-label="پاسخ‌های پیش‌نمایش JSON" dir="ltr" rows={8} style={{ fontFamily: 'ui-monospace,monospace', fontSize: 12 }} value={answers} onChange={(e) => setAnswers(e.target.value)} /></label>
    <button type="button" className="btn sm" disabled={busy || !testKey} onClick={() => void preview()}>{busy ? 'در حال محاسبه…' : 'محاسبهٔ نتیجه'}</button>
    {message && <p role="status" className="taste-admin-error">{message}</p>}
    {result && <pre className="taste-admin-output" dir="ltr">{JSON.stringify(result, null, 2)}</pre>}
  </section>;
}

function EventReport() {
  const [report, setReport] = useState<Row | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    setError('');
    try { setReport(await api<Row>('/catalog/admin/taste-builder/events')); }
    catch (e) { setError(e instanceof Error ? e.message : 'دریافت گزارش انجام نشد.'); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  return <section className="stack">
    <h2>رویدادها و شمارنده‌های تجمیعی</h2>
    <p className="muted">گزارش بر پایهٔ شمارندهٔ روزانه است؛ هیچ پاسخ، شناسهٔ کاربر یا شناسهٔ بازدید ذخیره نمی‌شود.</p>
    <button type="button" className="btn secondary sm" onClick={() => void load()}>تازه‌سازی گزارش</button>
    {error && <p role="alert" className="taste-admin-error">{error}</p>}
    {report && <>
      <div className="taste-admin-list" aria-label="جمع شمارنده‌ها">
        {(report.summary || []).map((row: Row) => <article key={row.event} className="card"><strong>{row.event}</strong><p>{Number(row.count).toLocaleString('fa-IR')}</p></article>)}
        {!report.summary?.length && <p className="muted">هنوز رویدادی ثبت نشده است.</p>}
      </div>
      <div className="taste-admin-table-wrap"><table className="taste-admin-table">
        <thead><tr><th>روز</th><th>رویداد</th><th>تست / ورودی</th><th>پرسش / اسلات</th><th>هشدار</th><th>شمار</th></tr></thead>
        <tbody>{(report.items || []).map((row: Row, index: number) => <tr key={`${row.day}-${row.event}-${index}`}>
          <td>{row.day}</td><td>{row.event}</td><td>{[row.test_key, row.entry_key].filter(Boolean).join(' / ') || '—'}</td>
          <td>{[row.question_key, row.slot_key].filter(Boolean).join(' / ') || '—'}</td><td>{row.warning_code || '—'}</td><td>{Number(row.count).toLocaleString('fa-IR')}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="muted">{report.total_count} گروه روزانه · نمایش حداکثر {report.limit} گروه در هر بار</p>
    </>}
  </section>;
}

export default function TasteBuilderAdminPage() {
  const { ready } = useRequireAdmin();
  const [screen, setScreen] = useState('slots');
  const current = useMemo(() => screens.find((item) => item.key === screen), [screen]);
  if (!ready) return <p className="muted" role="status">در حال بررسی دسترسی…</p>;
  if (!FEATURES.tasteBuilderAdmin) return <main className="stack"><h1>ست‌ساز و طعم‌شناسی</h1><p className="muted">این بخش در تنظیمات این فروشگاه خاموش است.</p></main>;

  function renderScreen() {
    if (resources[screen]) return <JsonResourceManager config={resources[screen]} />;
    if (screen === 'questions' || screen === 'options') return <NestedTasteManager kind={screen} />;
    if (screen === 'builderCoverage') return <CoveragePanel kind="builder" />;
    if (screen === 'tasteCoverage') return <CoveragePanel kind="taste" />;
    if (screen === 'pairTest' || screen === 'builderSettings') return <BuilderTools screen={screen} />;
    if (screen === 'preview') return <TastePreview />;
    if (screen === 'events') return <EventReport />;
    return null;
  }

  return <main className="stack taste-admin-page">
    <header className="stack">
      <h1 style={{ margin: 0 }}>ست‌ساز قلیان و طعم‌شناسی</h1>
      <p className="muted">مدیریت رابط‌ها، سازگاری و آزمون‌ها بر پایهٔ دادهٔ واقعی کاتالوگ.</p>
    </header>
    <nav className="taste-admin-nav" aria-label="بخش‌های ست‌ساز و طعم‌شناسی">
      {['ست‌ساز', 'طعم‌شناسی', 'گزارش‌ها'].map((group) => <section key={group} className="stack">
        <strong>{group}</strong><div className="row" style={{ flexWrap: 'wrap' }}>
          {screens.filter((item) => item.group === group).map((item) => <button type="button" key={item.key}
            aria-pressed={screen === item.key} className={`chip ${screen === item.key ? 'active' : ''}`} onClick={() => setScreen(item.key)}>{item.label}</button>)}
        </div>
      </section>)}
    </nav>
    <section className="card stack" aria-labelledby="taste-admin-current-screen">
      <h2 id="taste-admin-current-screen" className="sr-only">{current?.label || 'مدیریت داده'}</h2>
      {renderScreen()}
    </section>
  </main>;
}
