'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { offerDeliveryText, type SellerDelivery } from '@/lib/delivery';
import SellerRating, { RatingVendor } from '@/components/shop/SellerRating';
import PlatformStoreMark from '@/components/shop/PlatformStoreMark';

export type PublicOffer = {
  id: number; product_id: number; price_toman: number | null; in_stock: boolean; sale_mode: string; min_order_qty: number;
  member_price_toman?: number | null; member_price_active?: boolean;
  fulfillment_modes: string[];
  vendor: RatingVendor & { kind: string; city?: string; logo_url?: string | null;
    is_platform_store?: boolean; delivery?: SellerDelivery };
};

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
      <p className="muted">{offerDeliveryText(offer.fulfillment_modes, offer.vendor.delivery)}</p>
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
