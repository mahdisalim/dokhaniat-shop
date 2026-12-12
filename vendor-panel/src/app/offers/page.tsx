'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, faNum, MODE_FA, toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';
import WholesaleOfferFields, { emptyPack, PackFields, PackUnit } from '@/components/WholesaleOfferFields';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';
import { normalizeDigits } from '@/lib/digits';
import { COMMISSION_NOTE, commissionOf, feeForMode, pct, rateForSub, useRates } from '@/lib/commission';

type Offer = {
  id: number; product_id: number; price_toman: number; stock: number; reserved: number; is_active: boolean;
  fulfillment_modes: string[]; sale_mode: string; product: { id: number; name_fa: string; sku: string; slug: string; image_path?: string };
  fulfillment_modes_own?: string[];
  weight_grams?: number | null; product_weight_grams?: number | null;
} & Partial<PackFields>;
const grams = (v: string) => { const t = normalizeDigits(v).trim(); return t === '' ? null : Math.max(1, Math.floor(Number(t) || 0)); };
type Hit = { id: number; name_fa: string; sku: string; price_toman: number; subcategory_id?: number | null };

function tierErrorOf(error: unknown) {
  if (!(error instanceof ApiError) || error.code !== 'bad_tiers') return undefined;
  const detail = error.detail as { row?: number } | undefined;
  return { row: detail?.row ?? 0, message: error.message };
}

function OfferRow({ o, modes, wholesaleEnabled, vendorMode, packLabels, onSaved }: {
  o: Offer; modes: string[]; wholesaleEnabled: boolean; vendorMode: string; packLabels: Partial<Record<PackUnit, string>>; onSaved: (msg: string, err?: boolean) => void }) {
  const [price, setPrice] = useState(o.sale_mode === 'wholesale' ? '' : String(o.price_toman));
  const [saleMode, setSaleMode] = useState(wholesaleEnabled && vendorMode === 'wholesale_only' ? 'wholesale' : o.sale_mode);
  const [pack, setPack] = useState<PackFields>({
    pack_unit: o.pack_unit ?? emptyPack.pack_unit,
    units_per_pack: o.units_per_pack ?? 1,
    min_order_qty: o.min_order_qty ?? 1,
    pack_weight_grams: o.pack_weight_grams ?? null,
    tiers: o.tiers?.length ? o.tiers : emptyPack.tiers,
  });
  const [stock, setStock] = useState(String(o.stock));
  const [active, setActive] = useState(o.is_active);
  const [fm, setFm] = useState<string[]>(o.fulfillment_modes_own || o.fulfillment_modes);
  const [w, setW] = useState(o.weight_grams ? String(o.weight_grams) : '');
  const [busy, setBusy] = useState(false);
  const [tierError, setTierError] = useState<ReturnType<typeof tierErrorOf>>();
  async function saveInline(field: 'price_toman' | 'stock', value: string) {
    const next = Number(value);
    if (busy || !value || !Number.isInteger(next) || next === o[field] || next < (field === 'stock' ? o.reserved : 1)) return;
    setBusy(true);
    try {
      await vapi(`/offers/${o.id}`, { method: 'PATCH', body: JSON.stringify({ [field]: next }) });
      onSaved('ذخیره شد');
    } catch (e) { onSaved((e as Error).message, true); } finally { setBusy(false); }
  }
  async function save() {
    setBusy(true);
    try {
      await vapi(`/offers/${o.id}`, { method: 'PATCH', body: JSON.stringify({ ...(saleMode !== 'wholesale' ? { price_toman: Number(price) } : {}), stock: Number(stock), is_active: active,
        fulfillment_modes: fm, weight_grams: grams(w),
        ...(wholesaleEnabled && saleMode !== 'retail' ? { ...pack, sale_mode: saleMode } :
          saleMode !== o.sale_mode ? { sale_mode: saleMode } : {}) }) });
      setTierError(undefined);
      onSaved(`پیشنهاد «${o.product?.name_fa}» ذخیره شد`);
    } catch (e) {
      const rowError = tierErrorOf(e);
      if (rowError) setTierError(rowError);
      else onSaved((e as Error).message, true);
    } finally { setBusy(false); }
  }
  return (
    <>
    <tr>
      <td data-label="کالا">{o.product?.image_path && <img src={o.product.image_path} alt="" width={40} height={40} loading="lazy" />} {o.product?.name_fa}<div className="muted" dir="ltr" style={{ fontSize: 12 }}>{o.product?.sku}</div></td>
      <td data-label="قیمت (تومان)">
        {saleMode !== 'wholesale' && <MoneyInput className="input" style={{ width: 130 }} min={1} value={price ? Number(price) : null} onChange={(value) => setPrice(value === null ? '' : String(value))}
          onBlur={(e) => { if (o.sale_mode !== 'wholesale' && saleMode === o.sale_mode) void saveInline('price_toman', normalizeDigits(e.currentTarget.value).replace(/[\s,٬]/g, '')); }} ariaLabel="قیمت خرده به تومان" />}
        {saleMode !== 'retail' && <span className="vp-pill">{saleMode === 'both' ? 'هر دو' : 'عمده'} · حداقل {faNum(pack.min_order_qty)}</span>}
        {wholesaleEnabled && vendorMode === 'both' && <select className="input" aria-label="نوع فروش کالا" value={saleMode} onChange={(e) => setSaleMode(e.target.value)}>
          <option value="retail">خرده</option><option value="wholesale">عمده</option><option value="both">هر دو</option>
        </select>}
      </td>
      <td data-label="موجودی"><NumberInput className="input" style={{ width: 90 }} ariaLabel={`موجودی کالای ${o.product?.name_fa}`} min={o.reserved} value={stock ? Number(stock) : null} onChange={(value) => setStock(value === null ? '' : String(value))} onBlur={(e) => void saveInline('stock', normalizeDigits(e.currentTarget.value).replace(/[\s,٬]/g, ''))} />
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
      <td><button className="btn sm" onClick={save} disabled={busy}>ذخیره</button></td>
    </tr>
    {wholesaleEnabled && saleMode !== 'retail' && <tr><td colSpan={7}>
      <WholesaleOfferFields value={pack} onChange={(value) => { setTierError(undefined); setPack(value); }} stock={Number(stock)} retailPrice={saleMode === 'both' ? Number(price) : undefined} tierError={tierError} packLabels={packLabels} />
    </td></tr>}
    </>
  );
}

export default function OffersPage() {
  const { profile } = useVendor({ needApproved: true });
  const [offers, setOffers] = useState<Offer[]>([]);
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<Hit[]>([]);
  const [pick, setPick] = useState<Hit | null>(null);
  const [price, setPrice] = useState('');
  const [channel, setChannel] = useState('retail');
  const [filter, setFilter] = useState('all');
  useEffect(() => { if (new URLSearchParams(location.search).get('filter') === 'out-of-stock') setFilter('out-of-stock'); }, []);
  const [pack, setPack] = useState<PackFields>(emptyPack);
  const [packLabels, setPackLabels] = useState<Partial<Record<PackUnit, string>>>({});
  const [stock, setStock] = useState('');
  const [fm, setFm] = useState<string[]>([]);
  const [nw, setNw] = useState('');
  const [tierError, setTierError] = useState<ReturnType<typeof tierErrorOf>>();
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const wholesaleEnabled = !!profile?.wholesale_enabled;
  const saleMode = wholesaleEnabled && profile?.sales_mode === 'wholesale_only' ? 'wholesale' : channel;
  const rates = useRates(saleMode === 'wholesale' ? 'wholesale' : 'retail');
  const load = useCallback(() => { vapi<Offer[]>('/offers').then(setOffers).catch((e) => setMsg({ t: (e as Error).message, err: true })); }, []);
  useEffect(() => { if (profile?.status === 'approved') { load(); } }, [profile, load]);
  useEffect(() => {
    if (!wholesaleEnabled) return;
    vapi<{ default_pack_unit: PackFields['pack_unit']; default_units_per_pack: number; pack_labels?: Partial<Record<PackUnit, string>> }>('/me/wholesale')
      .then((r) => {
        setPack({ ...emptyPack, pack_unit: r.default_pack_unit, units_per_pack: r.default_units_per_pack });
        setPackLabels(r.pack_labels || {});
      })
      .catch(() => {});
  }, [wholesaleEnabled]);
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const h = setTimeout(() => { vapi<Hit[]>(`/products/search?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])); }, 300);
    return () => clearTimeout(h);
  }, [q]);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!pick) return;
    try {
      await vapi('/offers', { method: 'POST', body: JSON.stringify({ product_id: pick.id, ...(saleMode !== 'wholesale' ? { price_toman: Number(price) } : {}),
        stock: Number(stock || 0), fulfillment_modes: fm, is_active: true, weight_grams: grams(nw),
        ...(wholesaleEnabled && saleMode !== 'retail' ? { sale_mode: saleMode, ...pack } : {}) }) });
      setMsg({ t: `پیشنهاد شما برای «${pick.name_fa}» ثبت شد` });
      setTierError(undefined);
      setPick(null); setQ(''); setPrice(''); setStock(''); setNw('');
      load();
    } catch (ex) {
      const rowError = tierErrorOf(ex);
      if (rowError) setTierError(rowError);
      else setMsg({ t: (ex as Error).message, err: true });
    }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>کالاهای من</h1>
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
            {q.trim().length >= 2 && hits.length === 0 && <p className="muted" style={{ margin: 0 }}><Link href="/requests">پیدا نکردید؟ درخواست افزودن</Link></p>}
          </>
        ) : (
          <form className="vp-form" onSubmit={create}>
            <div className="full row" style={{ justifyContent: 'space-between' }}><b>{pick.name_fa}</b><button type="button" className="btn secondary sm" onClick={() => setPick(null)}>تغییر کالا</button></div>
            {rates && (() => {
              const r = rateForSub(rates, pick.subcategory_id)!;
              const p = saleMode === 'wholesale' ? pack.tiers[0].price_toman : Number(price) || 0;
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
            {wholesaleEnabled && profile.sales_mode === 'both' && <label className="stack full">نوع فروش این کالا
              <select className="input" value={channel} onChange={(e) => setChannel(e.target.value)}>
                <option value="retail">خرده</option><option value="wholesale">عمده</option><option value="both">هر دو</option>
              </select>
            </label>}
            {saleMode !== 'retail' && <div className="full"><WholesaleOfferFields value={pack} onChange={(value) => { setTierError(undefined); setPack(value); }} stock={Number(stock)} retailPrice={saleMode === 'both' ? Number(price) : undefined} tierError={tierError} packLabels={packLabels} /></div>}
            {saleMode !== 'wholesale' && <div><label className="label" htmlFor="np">قیمت خرده (تومان)</label><MoneyInput id="np" className="input" min={1} value={price ? Number(price) : null} onChange={(value) => setPrice(value === null ? '' : String(value))} required ariaLabel="قیمت خرده به تومان" /></div>}
            <div><label className="label" htmlFor="ns">موجودی شما</label><NumberInput id="ns" ariaLabel="موجودی کالا" min={0} value={stock ? Number(stock) : null} onChange={(value) => setStock(value === null ? '' : String(value))} required /></div>
            <div><label className="label" htmlFor="nw">وزن بسته (گرم) <span className="muted">(برای روش‌های ارسال وزنی)</span></label><input id="nw" className="input" inputMode="numeric" dir="ltr" value={nw} onChange={(e) => setNw(e.target.value)} /></div>
            <details className="full"><summary>تنظیمات بیشتر</summary><fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend className="label">روش‌های تحویل این پیشنهاد</legend>
              <div className="row">{profile.delivery_modes.map((m) => (
                <label key={m} className="vp-check"><input type="checkbox" checked={fm.includes(m)} onChange={() => setFm(fm.includes(m) ? fm.filter((x) => x !== m) : [...fm, m])} />{MODE_FA[m]}</label>
              ))}</div></fieldset></details>
            <div className="full"><button className="btn">ثبت پیشنهاد</button></div>
          </form>
        )}
      </div>
      {wholesaleEnabled && <label className="stack">نمایش کالاها
        <select className="input" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="all">همه</option><option value="out-of-stock">ناموجود</option><option value="retail">خرده</option>
          <option value="wholesale">عمده</option><option value="both">هر دو</option>
          {profile.sales_mode === 'both' && <option value="needs-retail">نیازمند قیمت خرده</option>}
        </select>
      </label>}
      <div className="card vp-table-wrap">
        {offers.length === 0 ? <Empty title="هنوز پیشنهادی ثبت نکرده‌اید" body="کالای موردنظر را در کادر بالا جست‌وجو کنید و قیمت و موجودی خودتان را بگذارید." /> : (
          <table className="table vp-rtable">
            <thead><tr><th scope="col">کالا</th><th scope="col">قیمت (تومان)</th><th scope="col">موجودی</th><th scope="col">وزن بسته (گرم)</th><th scope="col">تحویل</th><th scope="col">وضعیت</th><th scope="col">عملیات</th></tr></thead>
            <tbody>{offers.filter((o) => filter === 'all' || (filter === 'out-of-stock' ? o.stock <= o.reserved : o.sale_mode === (filter === 'needs-retail' ? 'wholesale' : filter))).map((o) => <OfferRow key={o.id} o={o} modes={profile.delivery_modes} wholesaleEnabled={wholesaleEnabled} vendorMode={profile.sales_mode} packLabels={packLabels} onSaved={(t, err) => { setMsg({ t, err }); if (!err) load(); }} />)}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
