'use client';
/**
 * Shipping fee, VAT and official-invoice settings (#23). Everything is OFF/0 by default;
 * nothing is pre-filled: the real fees, VAT rate and company details come from the shop owner.
 */
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';

type Method = { code: string; label_fa: string; fee_toman: number; free_over_toman: number | null; note_fa: string; active: boolean };
type Seller = { company_name: string; national_id: string; economic_code: string; registration_no: string; address: string; postal_code: string };
type Settings = {
  shipping: { enabled: boolean; methods: Method[] };
  vat: { enabled: boolean; percent: number; apply_to_shipping: boolean; label_fa: string };
  official_invoice: { enabled: boolean; seller: Seller };
};

const EMPTY_METHOD: Method = { code: '', label_fa: '', fee_toman: 0, free_over_toman: null, note_fa: '', active: true };
const SELLER_FIELDS: [keyof Seller, string, boolean][] = [
  ['company_name', 'نام شرکت / فروشنده', false],
  ['national_id', 'شناسه ملی', true],
  ['economic_code', 'کد اقتصادی', true],
  ['registration_no', 'شماره ثبت', true],
  ['postal_code', 'کد پستی', true],
  ['address', 'نشانی', false],
];

export default function CommerceSettings() {
  const toast = useToast();
  const [s, setS] = useState<Settings | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Settings>('/orders/admin/commerce-settings').then(setS).catch((e) => toast.push(String(e.message || e), 'danger'));
  }, []); // eslint-disable-line

  if (!s) return <section className="card"><p className="muted" style={{ margin: 0 }}>…</p></section>;

  const setMethod = (i: number, patch: Partial<Method>) =>
    setS({ ...s, shipping: { ...s.shipping, methods: s.shipping.methods.map((m, j) => (j === i ? { ...m, ...patch } : m)) } });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!s) return;
    setBusy(true);
    try {
      const body: Settings = {
        ...s,
        shipping: {
          ...s.shipping,
          methods: s.shipping.methods
            .filter((m) => m.code.trim() || m.label_fa.trim())
            .map((m) => ({ ...m, code: m.code.trim().toLowerCase(), fee_toman: Number(m.fee_toman) || 0, free_over_toman: m.free_over_toman === null || (m.free_over_toman as unknown) === '' ? null : Number(m.free_over_toman) })),
        },
        vat: { ...s.vat, percent: Number(s.vat.percent) || 0 },
      };
      const saved = await api<Settings>('/orders/admin/commerce-settings', { method: 'PUT', body: JSON.stringify(body) });
      setS(saved);
      toast.push('تنظیمات ارسال، مالیات و فاکتور ذخیره شد', 'ok');
    } catch (err: any) { toast.push(String(err.message || err), 'danger'); }
    finally { setBusy(false); }
  }

  return (
    <section className="card stack" id="commerce-settings">
      <h2 style={{ margin: 0, fontSize: '1.05rem' }}>ارسال، مالیات و فاکتور رسمی</h2>
      <p className="muted" style={{ margin: 0 }}>
        همه‌ی این موارد به‌طور پیش‌فرض خاموش‌اند و مبلغ سفارش فقط جمع اقلام منهای تخفیف است. مبلغ‌ها و نرخ‌ها را از روی اطلاعات واقعی وارد کنید.
      </p>
      <form className="stack" onSubmit={save}>
        <fieldset className="stack commerce-box">
          <legend>هزینه‌ی ارسال</legend>
          <label className="row" style={{ gap: 8, alignItems: 'center' }}>
            <input type="checkbox" checked={s.shipping.enabled} onChange={(e) => setS({ ...s, shipping: { ...s.shipping, enabled: e.target.checked } })} />
            <span>هزینه‌ی ارسال در پرداخت محاسبه شود</span>
          </label>
          {s.shipping.methods.map((m, i) => (
            <div key={i} className="commerce-method">
              <label className="stack" style={{ gap: 2 }}><span className="label">کد (انگلیسی)</span>
                <input className="input" dir="ltr" value={m.code} placeholder="post" onChange={(e) => setMethod(i, { code: e.target.value })} /></label>
              <label className="stack" style={{ gap: 2 }}><span className="label">نام روش</span>
                <input className="input" value={m.label_fa} placeholder="مثلاً پست پیشتاز" onChange={(e) => setMethod(i, { label_fa: e.target.value })} /></label>
              <label className="stack" style={{ gap: 2 }}><span className="label">هزینه (تومان)</span>
                <input className="input" type="number" min={0} dir="ltr" value={m.fee_toman} onChange={(e) => setMethod(i, { fee_toman: Number(e.target.value) })} /></label>
              <label className="stack" style={{ gap: 2 }}><span className="label">رایگان از مبلغ (اختیاری)</span>
                <input className="input" type="number" min={0} dir="ltr" value={m.free_over_toman ?? ''} onChange={(e) => setMethod(i, { free_over_toman: e.target.value === '' ? null : Number(e.target.value) })} /></label>
              <label className="stack" style={{ gap: 2, gridColumn: '1 / -1' }}><span className="label">توضیح برای مشتری (اختیاری)</span>
                <input className="input" value={m.note_fa} onChange={(e) => setMethod(i, { note_fa: e.target.value })} /></label>
              <div className="row" style={{ gap: 8, alignItems: 'center', gridColumn: '1 / -1' }}>
                <label className="row" style={{ gap: 6, alignItems: 'center' }}>
                  <input type="checkbox" checked={m.active} onChange={(e) => setMethod(i, { active: e.target.checked })} /> فعال
                </label>
                <button type="button" className="btn sm ghost" onClick={() => setS({ ...s, shipping: { ...s.shipping, methods: s.shipping.methods.filter((_, j) => j !== i) } })}>حذف روش</button>
              </div>
            </div>
          ))}
          <button type="button" className="btn sm secondary" style={{ alignSelf: 'flex-start' }}
            onClick={() => setS({ ...s, shipping: { ...s.shipping, methods: [...s.shipping.methods, { ...EMPTY_METHOD }] } })}>+ افزودن روش ارسال</button>
        </fieldset>

        <fieldset className="stack commerce-box">
          <legend>مالیات بر ارزش افزوده</legend>
          <label className="row" style={{ gap: 8, alignItems: 'center' }}>
            <input type="checkbox" checked={s.vat.enabled} onChange={(e) => setS({ ...s, vat: { ...s.vat, enabled: e.target.checked } })} />
            <span>مالیات به مبلغ سفارش اضافه شود</span>
          </label>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <label className="stack" style={{ gap: 2 }}><span className="label">نرخ (درصد)</span>
              <input className="input" type="number" min={0} max={100} step="0.1" dir="ltr" style={{ maxWidth: 120 }} value={s.vat.percent}
                onChange={(e) => setS({ ...s, vat: { ...s.vat, percent: Number(e.target.value) } })} /></label>
            <label className="row" style={{ gap: 6, alignItems: 'center' }}>
              <input type="checkbox" checked={s.vat.apply_to_shipping} onChange={(e) => setS({ ...s, vat: { ...s.vat, apply_to_shipping: e.target.checked } })} />
              روی هزینه‌ی ارسال هم محاسبه شود
            </label>
          </div>
        </fieldset>

        <fieldset className="stack commerce-box">
          <legend>فاکتور رسمی (حقوقی)</legend>
          <label className="row" style={{ gap: 8, alignItems: 'center' }}>
            <input type="checkbox" checked={s.official_invoice.enabled} onChange={(e) => setS({ ...s, official_invoice: { ...s.official_invoice, enabled: e.target.checked } })} />
            <span>خریدار بتواند هنگام پرداخت فاکتور رسمی شرکتی درخواست کند</span>
          </label>
          <p className="muted" style={{ margin: 0 }}>مشخصات فروشنده روی فاکتور رسمی چاپ می‌شود.</p>
          <div className="cms-grid">
            {SELLER_FIELDS.map(([k, label, ltr]) => (
              <label key={k} className="stack" style={{ gap: 2 }}><span className="label">{label}</span>
                <input className="input" dir={ltr ? 'ltr' : undefined} value={s.official_invoice.seller[k] || ''}
                  onChange={(e) => setS({ ...s, official_invoice: { ...s.official_invoice, seller: { ...s.official_invoice.seller, [k]: e.target.value } } })} /></label>
            ))}
          </div>
        </fieldset>
        <button className="btn" type="submit" disabled={busy} style={{ alignSelf: 'flex-start' }}>{busy ? '…' : 'ذخیره تنظیمات ارسال و مالیات'}</button>
      </form>
    </section>
  );
}
