'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { TasteBuilderNestedManager, TasteBuilderResourceManager, type ResourceConfig } from '@/components/admin/TasteBuilderAdminForms';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Row = Record<string, any>;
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

const JsonResourceManager = TasteBuilderResourceManager;

const NestedTasteManager = TasteBuilderNestedManager;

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
        <label className="stack"><span>رفتار با سازگاری نامشخص</span><select className="input" value={settings.unknown_policy === 'block' ? 'allow_with_warning' : (settings.unknown_policy || 'allow_with_warning')} onChange={(e) => setSettings({ ...settings, unknown_policy: e.target.value })}>
          <option value="allow_with_warning">اجازه با هشدار</option>
        </select></label>
        <p className="muted">سازگاری نامشخص یا ناسازگار فقط هشدار می‌دهد و هرگز مانع ساخت یا خرید نمی‌شود.</p>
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
