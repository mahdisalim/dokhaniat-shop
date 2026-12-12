'use client';
import { useEffect, useState } from 'react';
import { faNum, vapi } from '@/lib/api';
import { pct, useRates } from '@/lib/commission';
import Msg from '@/components/Msg';
import { Loading } from '@/components/States';
import { PACK_UNITS, PackUnit } from '@/components/WholesaleOfferFields';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';

const modes = { retail_only: 'خرده', wholesale_only: 'عمده', both: 'هر دو' };

type Settings = {
  sales_mode: keyof typeof modes;
  wholesale_min_order_toman: number | null;
  wholesale_price_visibility: 'everyone' | 'approved_only';
  wholesale_required_docs: string[];
  default_pack_unit: PackUnit;
  default_units_per_pack: number;
  wholesale_suspended: boolean;
  wholesale_suspended_reason: string | null;
  affected_retail_count: number;
  pack_labels?: Partial<Record<PackUnit, string>>;
  document_options: { key: string; label_fa: string; required?: boolean }[];
};

export default function WholesaleSettings() {
  const [values, setValues] = useState<Settings | null>(null);
  const [savedMode, setSavedMode] = useState<Settings['sales_mode']>();
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [channel, setChannel] = useState('retail');
  const rates = useRates(channel);

  useEffect(() => {
    vapi<Settings>('/me/wholesale').then((r) => {
      setValues(r);
      setSavedMode(r.sales_mode);
    }).catch((e) => setError(e.message));
  }, []);

  if (!values) return error ? <Msg kind="err" text={error} /> : <Loading />;

  const count = values.affected_retail_count;
  const needsConfirmation = savedMode !== 'wholesale_only' && values.sales_mode === 'wholesale_only' && count > 0;
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!values) return;
    if (needsConfirmation && !confirm) { setConfirm(true); return; }
    setBusy(true);
    setError('');
    setSaved(false);
    try {
      const result = await vapi<Settings>('/me/wholesale', {
        method: 'PUT', body: JSON.stringify({ ...values, confirm_mode_change: confirm }),
      });
      setValues(result); setSavedMode(result.sales_mode); setSaved(true); setConfirm(false);
    } catch (e) {
      setError((e as Error).message);
    } finally { setBusy(false); }
  }

  return (
    <div className="stack">
      {values.wholesale_suspended && <p className="vp-banner bad" role="alert">فروش عمده متوقف است. {values.wholesale_suspended_reason}</p>}
      <form className="stack" onSubmit={save}>
        <fieldset className="stack vp-fieldset" disabled={busy || values.wholesale_suspended}>
          <legend className="label">نوع فروش</legend>
          <div className="vp-tabs" role="group" aria-label="نوع فروش">
            {(Object.keys(modes) as Settings['sales_mode'][]).map((mode) => (
              <button key={mode} type="button" className={values.sales_mode === mode ? 'on' : ''}
                aria-pressed={values.sales_mode === mode} onClick={() => { setConfirm(false); setValues({ ...values, sales_mode: mode }); }}>
                {modes[mode]}
              </button>
            ))}
          </div>
          {values.sales_mode !== 'retail_only' && <>
            <label className="stack">حداقل مبلغ سفارش عمده (تومان)
              <MoneyInput ariaLabel="حداقل مبلغ سفارش عمده به تومان" min={1} value={values.wholesale_min_order_toman}
                onChange={(value) => setValues({ ...values, wholesale_min_order_toman: value })} />
            </label>
            <label className="stack">چه کسی قیمت عمده را ببیند؟
              <select className="input" value={values.wholesale_price_visibility} onChange={(e) => setValues({
                ...values, wholesale_price_visibility: e.target.value as Settings['wholesale_price_visibility'],
              })}>
                <option value="approved_only">فقط خریداران تأییدشدهٔ من</option><option value="everyone">همه</option>
              </select>
            </label>
            <div className="vp-form">
              <label className="stack">نوع بستهٔ پیش‌فرض
                <select className="input" value={values.default_pack_unit} onChange={(e) => setValues({ ...values, default_pack_unit: e.target.value as PackUnit })}>
                  {(Object.keys(PACK_UNITS) as PackUnit[]).map((key) => <option key={key} value={key}>{values.pack_labels?.[key] || PACK_UNITS[key]}</option>)}
                </select>
              </label>
              <label className="stack">تعداد در بستهٔ پیش‌فرض
                <NumberInput ariaLabel="تعداد در بستهٔ پیش‌فرض" min={1} max={10000} required value={values.default_units_per_pack || null}
                  onChange={(value) => setValues({ ...values, default_units_per_pack: value ?? 0 })} />
              </label>
            </div>
            {values.document_options.length > 0 && <fieldset className="vp-fieldset stack">
              <legend className="label">مدارک خریدار عمده</legend>
              <small className="muted">هرچه کمتر بخواهید، درخواست بیشتری می‌گیرید.</small>
              {values.document_options.map((doc) => (
                <label key={doc.key} className="vp-check">
                  <input type="checkbox" disabled={doc.required} checked={doc.required || values.wholesale_required_docs.includes(doc.key)}
                    onChange={(e) => setValues({ ...values, wholesale_required_docs: e.target.checked
                      ? [...values.wholesale_required_docs, doc.key] : values.wholesale_required_docs.filter((key) => key !== doc.key) })} />
                  {doc.label_fa}{doc.required ? ' · طبق قانون لازم است' : ''}
                </label>
              ))}
            </fieldset>}
          </>}
          {confirm && needsConfirmation && <p className="vp-banner warn" role="status">فروش خردهٔ {faNum(count)} کالای شما متوقف می‌شود. کالاها باقی می‌مانند.</p>}
          <div><button className="btn" type="submit">{confirm ? 'تأیید و ذخیره' : 'ذخیرهٔ نوع فروش'}</button></div>
        </fieldset>
        <Msg kind="err" text={error} />
        {saved && <Msg kind="ok" text="ذخیره شد" />}
      </form>
      <details className="card stack">
        <summary>کمیسیون</summary>
        <div className="vp-tabs" role="group" aria-label="کانال کمیسیون">
          <button type="button" className={channel === 'retail' ? 'on' : ''} onClick={() => setChannel('retail')}>خرده</button>
          <button type="button" className={channel === 'wholesale' ? 'on' : ''} onClick={() => setChannel('wholesale')}>عمده</button>
        </div>
        {rates?.channel === channel && <>
          <p>نرخ پیش‌فرض {pct(rates.default_bp)}</p>
          <ul>{rates.categories.map((cat) => <li key={cat.id}>{cat.name_fa} {pct(cat.effective_bp)}
            {cat.subcategories.length > 0 && <ul>{cat.subcategories.map((sub) => <li key={sub.id}>{sub.name_fa} {pct(sub.effective_bp)}</li>)}</ul>}
          </li>)}</ul>
        </>}
      </details>
    </div>
  );
}
