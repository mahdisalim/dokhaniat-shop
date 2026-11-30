'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { faNum, MODE_FA, toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';
import { COMMISSION_NOTE, commissionOf, feeForMode, pct, rateForSub, useRates } from '@/lib/commission';

type Offer = {
  id: number; product_id: number; price_toman: number; stock: number; reserved: number; is_active: boolean;
  fulfillment_modes: string[]; sale_mode: string; product: { id: number; name_fa: string; sku: string; slug: string };
  weight_grams?: number | null; product_weight_grams?: number | null;
};
const grams = (v: string) => { const t = v.replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d))).trim(); return t === '' ? null : Math.max(1, Math.floor(Number(t) || 0)); };
type Hit = { id: number; name_fa: string; sku: string; price_toman: number; subcategory_id?: number | null };

function OfferRow({ o, modes, onSaved }: { o: Offer; modes: string[]; onSaved: (msg: string, err?: boolean) => void }) {
  const [price, setPrice] = useState(String(o.price_toman));
  const [stock, setStock] = useState(String(o.stock));
  const [active, setActive] = useState(o.is_active);
  const [fm, setFm] = useState<string[]>(o.fulfillment_modes);
  const [w, setW] = useState(o.weight_grams ? String(o.weight_grams) : '');
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    try {
      await vapi(`/offers/${o.id}`, { method: 'PATCH', body: JSON.stringify({ price_toman: Number(price), stock: Number(stock), is_active: active, fulfillment_modes: fm, weight_grams: grams(w) }) });
      onSaved(`پیشنهاد «${o.product?.name_fa}» ذخیره شد`);
    } catch (e) { onSaved((e as Error).message, true); } finally { setBusy(false); }
  }
  return (
    <tr>
      <td data-label="کالا">{o.product?.name_fa}<div className="muted" dir="ltr" style={{ fontSize: 12 }}>{o.product?.sku}</div></td>
      <td data-label="قیمت (تومان)"><input className="input" style={{ width: 130 }} type="number" inputMode="numeric" min={1} value={price} onChange={(e) => setPrice(e.target.value)} aria-label="قیمت" /></td>
      <td data-label="موجودی"><input className="input" style={{ width: 90 }} type="number" inputMode="numeric" min={o.reserved} value={stock} onChange={(e) => setStock(e.target.value)} aria-label="موجودی" />
        {o.reserved > 0 && <div className="muted" style={{ fontSize: 12 }}>رزرو: {faNum(o.reserved)}</div>}</td>
      <td data-label="وزن بسته (گرم)"><div className="vp-weight">
        <input className="input" inputMode="numeric" dir="ltr" value={w} onChange={(e) => setW(e.target.value)} aria-label={`وزن بستهٔ «${o.product?.name_fa}» (گرم)`}
          placeholder={o.product_weight_grams ? String(o.product_weight_grams) : ''} /></div>
        {!w && !o.product_weight_grams && <div className="vp-weight-missing">وزن ثبت نشده؛ روش‌های ارسال وزنی برای این کالا نمایش داده نمی‌شود</div>}
        {!w && o.product_weight_grams ? <div className="muted" style={{ fontSize: 12 }}>وزن کالا: {faNum(o.product_weight_grams)} گرم</div> : null}</td>
      <td data-label="تحویل"><div className="stack" style={{ gap: 2 }}>{modes.map((m) => (
        <label key={m} className="vp-check" style={{ fontSize: 13 }}>
          <input type="checkbox" checked={fm.includes(m)} onChange={() => setFm(fm.includes(m) ? fm.filter((x) => x !== m) : [...fm, m])} />{MODE_FA[m]}
        </label>))}</div></td>
      <td data-label="وضعیت"><label className="vp-check"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />{active ? 'فعال' : 'غیرفعال'}</label></td>
      <td><button className="btn sm" onClick={save} disabled={busy || !fm.length}>ذخیره</button></td>
    </tr>
  );
}

export default function OffersPage() {
  const { profile } = useVendor({ needApproved: true });
  const [offers, setOffers] = useState<Offer[]>([]);
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<Hit[]>([]);
  const [pick, setPick] = useState<Hit | null>(null);
  const [price, setPrice] = useState('');
  const [stock, setStock] = useState('');
  const [fm, setFm] = useState<string[]>([]);
  const [nw, setNw] = useState('');
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const rates = useRates();
  const load = useCallback(() => { vapi<Offer[]>('/offers').then(setOffers).catch((e) => setMsg({ t: (e as Error).message, err: true })); }, []);
  useEffect(() => { if (profile?.status === 'approved') { load(); setFm(profile.delivery_modes); } }, [profile, load]);
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const h = setTimeout(() => { vapi<Hit[]>(`/products/search?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])); }, 300);
    return () => clearTimeout(h);
  }, [q]);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!pick) return;
    try {
      await vapi('/offers', { method: 'POST', body: JSON.stringify({ product_id: pick.id, price_toman: Number(price), stock: Number(stock || 0), fulfillment_modes: fm, is_active: true, weight_grams: grams(nw) }) });
      setMsg({ t: `پیشنهاد شما برای «${pick.name_fa}» ثبت شد` });
      setPick(null); setQ(''); setPrice(''); setStock(''); setNw('');
      load();
    } catch (ex) { setMsg({ t: (ex as Error).message, err: true }); }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>کالاهای من</h1>
      <Link className="btn secondary sm" href="/requests">درخواست کالای جدید</Link>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      <div className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.1rem' }}>افزودن پیشنهاد روی کالای موجود</h2>
        {!pick ? (
          <>
            <input className="input" placeholder="جست‌وجوی نام یا کد کالا…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="جست‌وجوی کالا" />
            {hits.length > 0 && (
              <div className="vp-search-results">
                {hits.map((h) => (
                  <button key={h.id} type="button" onClick={() => { setPick(h); setPrice(String(h.price_toman || '')); }}>
                    <span>{h.name_fa}</span>
                    <span className="vp-hit-meta">
                      {rates && <span className="vp-rate" title={COMMISSION_NOTE}>کمیسیون {pct(rateForSub(rates, h.subcategory_id)!.bp)}</span>}
                      <span className="muted">{toman(h.price_toman)}</span>
                    </span>
                  </button>
                ))}
              </div>
            )}
            {q.trim().length >= 2 && hits.length === 0 && <p className="muted" style={{ margin: 0 }}>کالایی پیدا نشد. می‌توانید <a href="/requests" style={{ textDecoration: 'underline' }}>درخواست کالای جدید</a> بدهید.</p>}
          </>
        ) : (
          <form className="vp-form" onSubmit={create}>
            <div className="full row" style={{ justifyContent: 'space-between' }}><b>{pick.name_fa}</b><button type="button" className="btn secondary sm" onClick={() => setPick(null)}>تغییر کالا</button></div>
            {rates && (() => {
              const r = rateForSub(rates, pick.subcategory_id)!;
              const p = Number(price) || 0;
              const fees = fm.filter((m) => feeForMode(rates, m) > 0);
              return (
                <div className="full vp-commission" role="note">
                  <div><b>کمیسیون این کالا: {pct(r.bp)}</b>{r.path ? <span className="muted"> · {r.path}</span> : <span className="muted"> · پیش‌فرض کلی</span>}</div>
                  {p > 0 && <div className="muted">روی هر عدد با قیمت {toman(p)}: حدود {toman(commissionOf(p, 1, r.bp))} کمیسیون</div>}
                  <div className="muted">{COMMISSION_NOTE}</div>
                  {fees.map((m) => <div key={m} className="muted">کارمزد ثابت «{MODE_FA[m]}»: {toman(feeForMode(rates, m))} به ازای هر سفارش (نه درصد فروش)</div>)}
                </div>
              );
            })()}
            <div><label className="label" htmlFor="np">قیمت شما (تومان)</label><input id="np" className="input" type="number" inputMode="numeric" min={1} value={price} onChange={(e) => setPrice(e.target.value)} required /></div>
            <div><label className="label" htmlFor="ns">موجودی شما</label><input id="ns" className="input" type="number" inputMode="numeric" min={0} value={stock} onChange={(e) => setStock(e.target.value)} required /></div>
            <div><label className="label" htmlFor="nw">وزن بسته (گرم) <span className="muted">(برای روش‌های ارسال وزنی)</span></label><input id="nw" className="input" inputMode="numeric" dir="ltr" value={nw} onChange={(e) => setNw(e.target.value)} /></div>
            <fieldset className="full" style={{ border: 0, padding: 0, margin: 0 }}><legend className="label">روش‌های تحویل این پیشنهاد</legend>
              <div className="row">{profile.delivery_modes.map((m) => (
                <label key={m} className="vp-check"><input type="checkbox" checked={fm.includes(m)} onChange={() => setFm(fm.includes(m) ? fm.filter((x) => x !== m) : [...fm, m])} />{MODE_FA[m]}</label>
              ))}</div></fieldset>
            <div className="full"><button className="btn" disabled={!fm.length}>ثبت پیشنهاد</button></div>
          </form>
        )}
      </div>
      <div className="card vp-table-wrap">
        {offers.length === 0 ? <Empty title="هنوز پیشنهادی ثبت نکرده‌اید" body="کالای موردنظر را در کادر بالا جست‌وجو کنید و قیمت و موجودی خودتان را بگذارید." /> : (
          <table className="table vp-rtable">
            <thead><tr><th>کالا</th><th>قیمت (تومان)</th><th>موجودی</th><th>وزن بسته (گرم)</th><th>تحویل</th><th>وضعیت</th><th /></tr></thead>
            <tbody>{offers.map((o) => <OfferRow key={o.id} o={o} modes={profile.delivery_modes} onSaved={(t, err) => { setMsg({ t, err }); if (!err) load(); }} />)}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
