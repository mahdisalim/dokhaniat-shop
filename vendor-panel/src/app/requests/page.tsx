'use client';
import { useCallback, useEffect, useState } from 'react';
import { toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';
import { COMMISSION_NOTE, pct, useRates } from '@/lib/commission';
import { MoneyInput } from '@/components/ui/NumericInput';

type Req = { id: number; name_fa: string; brand: string; category_hint: string; status: string; admin_note: string; catalog_product_id: number | null; suggested_price_toman: number | null; created_at: string };
const ST: Record<string, string> = { pending: 'در انتظار بررسی', approved: 'تأیید شد', rejected: 'رد شد' };

export default function RequestsPage() {
  const { profile } = useVendor({ needApproved: true });
  const [rows, setRows] = useState<Req[]>([]);
  const [f, setF] = useState({ name_fa: '', brand: '', category_hint: '', description_fa: '', reference_url: '', suggested_price_toman: '' });
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  // Phase 3a: pick the category step by step and see the commission % at each step
  const rates = useRates();
  const [catId, setCatId] = useState('');
  const [subId, setSubId] = useState('');
  const cat = rates?.categories.find((c) => String(c.id) === catId) || null;
  const sub = cat?.subcategories.find((x) => String(x.id) === subId) || null;
  const other = catId === 'other';
  const chosenBp = sub ? sub.effective_bp : cat ? cat.effective_bp : rates ? rates.default_bp : null;
  useEffect(() => {
    if (other || !rates) return;
    setF((x) => ({ ...x, category_hint: cat ? (sub ? `${cat.name_fa} › ${sub.name_fa}` : cat.name_fa) : '' }));
  }, [catId, subId, rates]); // eslint-disable-line
  const load = useCallback(() => { vapi<Req[]>('/product-requests').then(setRows).catch((e) => setMsg({ t: (e as Error).message, err: true })); }, []);
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile, load]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await vapi('/product-requests', { method: 'POST', body: JSON.stringify({ ...f, suggested_price_toman: f.suggested_price_toman ? Number(f.suggested_price_toman) : null }) });
      setMsg({ t: 'درخواست ثبت شد و برای مدیر ارسال شد.' });
      setF({ name_fa: '', brand: '', category_hint: '', description_fa: '', reference_url: '', suggested_price_toman: '' });
      setCatId(''); setSubId('');
      load();
    } catch (ex) { setMsg({ t: (ex as Error).message, err: true }); }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>درخواست کالای جدید</h1>
      <p className="muted" style={{ margin: 0 }}>اگر کالای شما در فهرست مرجع نیست، مشخصاتش را بفرستید. پس از تأیید مدیر، روی آن پیشنهاد ثبت می‌کنید.</p>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      <form className="card vp-form" onSubmit={submit}>
        <div><label className="label" htmlFor="rn">نام کالا</label><input id="rn" className="input" value={f.name_fa} onChange={set('name_fa')} required minLength={2} /></div>
        <div><label className="label" htmlFor="rb">برند</label><input id="rb" className="input" value={f.brand} onChange={set('brand')} /></div>
        {rates ? (
          <fieldset className="full" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="label">دسته پیشنهادی</legend>
            <div className="vp-catsteps">
              <div><label className="label" htmlFor="rc1">۱. دسته</label>
                <select id="rc1" className="input" value={catId} onChange={(e) => { setCatId(e.target.value); setSubId(''); if (e.target.value === 'other') setF((x) => ({ ...x, category_hint: '' })); }}>
                  <option value="">انتخاب کنید…</option>
                  {rates.categories.map((c) => <option key={c.id} value={c.id}>{c.name_fa} — کمیسیون {pct(c.effective_bp)}</option>)}
                  <option value="other">دسته‌ای مناسب نیست (نوشتن)</option>
                </select></div>
              {other ? (
                <div><label className="label" htmlFor="rc">نام دسته</label><input id="rc" className="input" value={f.category_hint} onChange={set('category_hint')} /></div>
              ) : (
                <div><label className="label" htmlFor="rc2">۲. زیردسته</label>
                  <select id="rc2" className="input" value={subId} onChange={(e) => setSubId(e.target.value)} disabled={!cat || !cat.subcategories.length}>
                    <option value="">{cat && !cat.subcategories.length ? 'زیردسته ندارد' : 'انتخاب کنید…'}</option>
                    {(cat?.subcategories || []).map((x) => <option key={x.id} value={x.id}>{x.name_fa} — کمیسیون {pct(x.effective_bp)}</option>)}
                  </select></div>
              )}
            </div>
            {chosenBp !== null && !other && (
              <div className="vp-commission" role="status" style={{ marginTop: 8 }}>
                <div><b>{cat ? `کمیسیون ${sub ? `«${cat.name_fa} › ${sub.name_fa}»` : `«${cat.name_fa}»`}: ${pct(chosenBp)}` : `کمیسیون پیش‌فرض: ${pct(chosenBp)}`}</b>
                  {cat && !sub && cat.subcategories.length > 0 && <span className="muted"> · با انتخاب زیردسته ممکن است تغییر کند</span>}</div>
                <div className="muted">{COMMISSION_NOTE} درصد نهایی پس از تأیید مدیر و تعیین دستهٔ کالای مرجع مشخص می‌شود.</div>
              </div>
            )}
          </fieldset>
        ) : (
          <div><label className="label" htmlFor="rc">دسته پیشنهادی</label><input id="rc" className="input" value={f.category_hint} onChange={set('category_hint')} /></div>
        )}
        <div><label className="label" htmlFor="rp">قیمت پیشنهادی (تومان)</label><MoneyInput id="rp" ariaLabel="قیمت پیشنهادی کالا به تومان" min={1} value={f.suggested_price_toman ? Number(f.suggested_price_toman) : null} onChange={(value) => setF({ ...f, suggested_price_toman: value === null ? '' : String(value) })} /></div>
        <div className="full"><label className="label" htmlFor="ru">لینک مرجع</label><input id="ru" className="input" dir="ltr" value={f.reference_url} onChange={set('reference_url')} /></div>
        <div className="full"><label className="label" htmlFor="rd">توضیحات</label><textarea id="rd" className="input" rows={3} value={f.description_fa} onChange={set('description_fa')} /></div>
        <div className="full"><button className="btn">ارسال درخواست</button></div>
      </form>
      <div className="card vp-table-wrap">
        {rows.length === 0 ? <Empty title="درخواستی ندارید" body="وقتی کالایی را در فهرست مرجع پیدا نکردید، از فرم بالا درخواست بدهید." /> : (
          <table className="table vp-rtable"><thead><tr><th>کالا</th><th>برند</th><th>قیمت پیشنهادی</th><th>وضعیت</th><th>یادداشت مدیر</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}><td data-label="کالا">{r.name_fa}</td><td data-label="برند">{r.brand || '—'}</td><td data-label="قیمت پیشنهادی">{r.suggested_price_toman ? toman(r.suggested_price_toman) : '—'}</td>
                <td data-label="وضعیت"><span className={`vp-pill ${r.status}`}>{ST[r.status] || r.status}</span>{r.catalog_product_id ? <div className="muted" style={{ fontSize: 12 }}>کالای مرجع #{r.catalog_product_id}</div> : null}</td>
                <td data-label="یادداشت مدیر">{r.admin_note || '—'}</td></tr>))}</tbody></table>
        )}
      </div>
    </div>
  );
}
