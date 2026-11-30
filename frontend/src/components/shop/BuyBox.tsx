'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { etaText, MODE_FA } from '@/lib/delivery';
import SellerRating, { RatingVendor } from '@/components/shop/SellerRating';
import PlatformStoreMark from '@/components/shop/PlatformStoreMark';

type Shipping = { pricing?: string; flat_toman?: number | null; free_over_toman?: number | null;
  eta_days_min?: number | null; eta_days_max?: number | null };
export type PublicOffer = {
  id: number; product_id: number; price_toman: number | null; in_stock: boolean; sale_mode: string; min_order_qty: number;
  fulfillment_modes: string[];
  vendor: RatingVendor & { kind: string; city?: string; logo_url?: string | null;
    is_platform_store?: boolean; delivery?: Record<string, Shipping & { methods?: Shipping[] }> };
};

function deliverySummary(offer: PublicOffer): string {
  const vendor = offer.vendor.delivery?.vendor_direct;
  const methods = (vendor?.methods || []).filter((row) => row.pricing === 'flat' && row.flat_toman != null);
  const favorite = methods.reduce<Shipping | null>((best, row) => (
    !best || Number(row.flat_toman) < Number(best.flat_toman) ? row : best
  ), null);
  if (!favorite) return offer.fulfillment_modes.map((mode) => MODE_FA[mode] || mode).join(' · ');
  const eta = etaText(favorite.eta_days_min, favorite.eta_days_max);
  const fee = favorite.flat_toman === 0 ? 'ارسال رایگان' : `ارسال از ${formatToman(favorite.flat_toman || 0)} تومان`;
  const threshold = favorite.free_over_toman ? `رایگان بالای ${formatToman(favorite.free_over_toman)} تومان` : '';
  return [fee, eta, threshold].filter(Boolean).join(' · ');
}

export default function BuyBox({ productId, onSelect, onAdd, busy }: {
  productId: number;
  onSelect: (offer: PublicOffer | null) => void;
  onAdd: (offer: PublicOffer) => void;
  busy: boolean;
}) {
  const [offers, setOffers] = useState<PublicOffer[]>([]);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    let current = true;
    api<PublicOffer[]>(`/catalog/products/${productId}/offers`, { auth: false })
      .then((rows) => { if (current) { setOffers(rows); onSelect(rows[0] || null); } })
      .catch(() => { if (current) onSelect(null); });
    return () => { current = false; };
  }, [productId, onSelect]);

  if (!offers.length) return null;
  return <section className="stack buybox">
    <h2>فروشندگان این کالا</h2>
    {(expanded ? offers : offers.slice(0, 4)).map((offer) => <article className="card stack" key={offer.id}>
      <div className="row">
        <Link href={`/vendors/${offer.vendor.slug}`}>{offer.vendor.name_fa}</Link>
        {offer.vendor.is_platform_store && <PlatformStoreMark />}
        {offer.vendor.city && <small className="muted">{offer.vendor.city}</small>}
      </div>
      <SellerRating vendor={offer.vendor} />
      <p className="muted">{deliverySummary(offer)}</p>
      <div className="row">
        <strong>{offer.price_toman != null && `${formatToman(offer.price_toman)} تومان`}</strong>
        <span className={`badge ${offer.in_stock ? 'ok' : 'danger'}`}>{offer.in_stock ? 'موجود' : 'ناموجود'}</span>
        <button type="button" className="btn sm" disabled={busy || !offer.in_stock} onClick={() => onAdd(offer)}>افزودن</button>
      </div>
    </article>)}
    {offers.length > 4 && <button className="btn secondary" type="button" aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}>{expanded ? 'نمایش کمتر' : 'همه'}</button>}
  </section>;
}
