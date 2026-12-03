'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, ensureAccessToken } from '@/lib/api';
import { changeBuyMode } from '@/lib/buyMode';
import { loginRequiredPath } from '@/lib/loginRequired';
import { offerDeliveryText, type SellerDelivery } from '@/lib/delivery';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import StickyAtcBar from '@/components/shop/StickyAtcBar';
import SellerRating, { RatingVendor } from '@/components/shop/SellerRating';
import PlatformStoreMark from '@/components/shop/PlatformStoreMark';
import WholesaleRequest, { ACCESS_LABEL, AccessStatus, BusinessDocument, DocumentKind } from '@/components/account/WholesaleRequest';

export const PACK_LABEL: Record<string, string> = { carton: 'کارتن', pack: 'بسته', box: 'جعبه', piece: 'عدد' };
type Offer = {
  id: number; vendor: RatingVendor & { city?: string; delivery?: SellerDelivery; is_platform_store?: boolean };
  fulfillment_modes?: string[]; in_stock: boolean; remaining?: number; pack_unit: string; units_per_pack: number; min_order_qty: number;
  price_toman: number | null; min_order_toman: number | null; access: AccessStatus | null; access_id?: number; reason?: string;
  tiers: { min_qty: number; price_toman: number }[];
};

function OfferRow({ offer, productId, request, refresh, active, select }: { active: boolean; select: () => void; offer: Offer; productId: number; request: () => void; refresh: () => void }) {
  const toast = useToast();
  const form = useRef<HTMLFormElement>(null);
  const unit = PACK_LABEL[offer.pack_unit] || PACK_LABEL.piece;
  const [qty, setQty] = useState(offer.min_order_qty);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const tier = [...offer.tiers].reverse().find((row) => row.min_qty <= qty);
  const next = offer.tiers.find((row) => row.min_qty > qty);
  const price = tier?.price_toman ?? offer.price_toman;

  const shipping = offerDeliveryText(offer.fulfillment_modes || [], offer.vendor.delivery);
  const badge = { approved: 'ok', requested: 'accent', suspended: 'danger', withdrawn: 'muted', rejected: 'muted' };

  async function add() {
    setBusy(true);
    setError('');
    try {
      await api('/orders/cart/items?channel=wholesale', {
        method: 'POST', body: JSON.stringify({ product_id: productId, qty, offer_id: offer.id }),
      });
      toast.push('به سبد عمده اضافه شد', 'ok');
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  return <article className="card stack">
    <div className="row">
      <Link href={`/vendors/${offer.vendor.slug}`}>{offer.vendor.name_fa}</Link>
      {offer.vendor.is_platform_store && <PlatformStoreMark />}
      {offer.vendor.city && <small className="muted">{offer.vendor.city}</small>}
    </div>
    <SellerRating vendor={offer.vendor} />
    {shipping && <p className="muted">{shipping}</p>}
    <span className={`badge ${offer.in_stock ? 'ok' : 'muted'}`}>{offer.in_stock ? 'موجود' : 'ناموجود'}</span>
    <p>{unit} {offer.units_per_pack.toLocaleString('fa-IR')}تایی · حداقل {offer.min_order_qty.toLocaleString('fa-IR')} {unit}
      {offer.min_order_toman && <> · حداقل خرید {formatToman(offer.min_order_toman)} تومان</>}</p>
    {offer.access && <p className={`badge ${badge[offer.access]}`}>{ACCESS_LABEL[offer.access]}</p>}
    <p>{price ? `${formatToman(price)} تومان / ${unit}` : 'قیمت عمده پس از تأیید فروشنده'}</p>
    {price && offer.units_per_pack > 1 && <small className="muted">
      معادل {formatToman(Math.round(price / offer.units_per_pack))} تومان برای هر عدد
    </small>}
    {offer.access === 'approved' && offer.in_stock && <form className="stack" ref={form} onFocus={select} onSubmit={(event) => { event.preventDefault(); void add(); }}>
      <label className="row">تعداد {unit}
        <input className="input" type="number" inputMode="numeric" min={offer.min_order_qty} step={1} required
          max={offer.remaining ?? undefined} value={qty || ''} onChange={(event) => setQty(event.target.valueAsNumber || 0)} />
      </label>
      {offer.remaining && <small>فقط {offer.remaining.toLocaleString('fa-IR')} {unit} باقی مانده</small>}
      {next && <small>{(next.min_qty - qty).toLocaleString('fa-IR')} {unit} دیگر تا قیمت {formatToman(next.price_toman)} تومان</small>}
      <button className="btn" disabled={busy || qty < offer.min_order_qty}>افزودن به سبد عمده</button>
    </form>}
    {active && offer.access === 'approved' && offer.in_stock && price !== null && <StickyAtcBar
      visibleWhenRef={form} price={price * qty} busy={busy} disabled={qty < offer.min_order_qty}
      label={`افزودن به سبد عمده — ${formatToman(price * qty)} تومان`} onAdd={() => form.current?.requestSubmit()} />}
    {offer.tiers.length > 1 && <div className="table-wrap" tabIndex={0} role="region" aria-label="قیمت پله‌ای">
      <table className="table">
        <caption>قیمت پله‌ای</caption>
        <thead><tr><th scope="col">حداقل {unit}</th><th scope="col">قیمت هر {unit}</th></tr></thead>
        <tbody>{offer.tiers.map((row) => <tr key={row.min_qty}><td>{row.min_qty.toLocaleString('fa-IR')}</td>
          <td>{formatToman(row.price_toman)} تومان</td></tr>)}</tbody>
      </table>
    </div>}
    {(!offer.access || offer.access === 'rejected' || offer.access === 'withdrawn') &&
      <button className="btn secondary" onClick={request}>درخواست خرید عمده</button>}
    {offer.reason && <p>{offer.reason}</p>}
    {offer.access === 'requested' && offer.access_id && <button className="btn ghost sm" type="button" disabled={busy}
      onClick={async () => {
        setBusy(true);
        try { await api(`/orders/wholesale/access/${offer.access_id}/withdraw`, { method: 'POST' }); refresh(); }
        catch (err) { setError((err as Error).message); } finally { setBusy(false); }
      }}>لغو درخواست</button>}
    {offer.access === 'suspended' && <Link href="/account/support">پشتیبانی</Link>}
    {error && <p role="alert">{error}</p>}
  </article>;
}

export default function WholesaleOffers({ productId }: { productId: number }) {
  const router = useRouter();
  const [data, setData] = useState<{ has_profile: boolean; items: Offer[] } | null>(null);
  const [activeOffer, setActiveOffer] = useState<number | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const [documents, setDocuments] = useState<BusinessDocument[]>([]);
  const [kinds, setKinds] = useState<DocumentKind[]>([]);
  const [error, setError] = useState('');
  function load() {
    setError('');
    api<{ has_profile: boolean; items: Offer[] }>(`/orders/wholesale/offers?product_id=${productId}`)
      .then(setData).catch((err: Error) => setError(err.message));
  }
  useEffect(load, [productId]);

  async function request(vendorId: number) {
    const next = window.location.pathname;
    try {
      if (!(await ensureAccessToken())) {
        router.push(loginRequiredPath(`/account/business?vendor=${vendorId}&next=${encodeURIComponent(next)}`, 'account'));
        return;
      }
      if (!data?.has_profile) {
        router.push(`/account/business?vendor=${vendorId}&next=${encodeURIComponent(next)}`);
        return;
      }
      const [profile, config] = await Promise.all([
        api<{ documents: BusinessDocument[] }>('/orders/b2b/me'),
        api<{ doc_types: DocumentKind[] }>('/orders/b2b/config', { auth: false }),
      ]);
      setDocuments(profile.documents);
      setKinds(config.doc_types);
      setSelected(vendorId);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const approved = data?.items.filter(offer => offer.access === 'approved' && offer.in_stock) || [];
  const activeId = approved.find(offer => offer.id === activeOffer)?.id ?? approved[0]?.id;
  return <section className="stack">
    <h2>فروشندگان این کالا</h2>
    {!data && !error && <div className="skeleton" style={{ height: 150 }} />}
    {error && <div role="alert">{error} <button className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {data?.items.length === 0 && <div className="card stack">
      <p>این کالا فروش عمده ندارد</p>
      <button className="btn secondary" onClick={() => changeBuyMode('retail')}>خرید خرده</button>
    </div>}
    {data?.items.slice(0, expanded ? undefined : 4).map((offer) => <OfferRow key={offer.id} offer={offer} productId={productId}
      active={offer.id === activeId} select={() => setActiveOffer(offer.id)} refresh={load} request={() => void request(offer.vendor.id)} />)}
    {data && data.items.length > 4 && <button className="btn ghost" aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}>{expanded ? 'کمتر' : 'همهٔ فروشندگان'}</button>}
    {selected && <WholesaleRequest vendorId={selected} documents={documents} kinds={kinds}
      close={() => setSelected(null)} onSent={load} />}
  </section>;
}
