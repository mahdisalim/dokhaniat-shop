'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';

export type PublicOffer = {
  id: number; product_id: number; price_toman: number; in_stock: boolean; sale_mode: string; min_order_qty: number;
  fulfillment_modes: string[]; vendor: { id: number; slug: string; name_fa: string; kind: string; city?: string; logo_url?: string | null };
};

const MODE_FA: Record<string, string> = { platform_shipping: 'ارسال از انبار مرکزی', vendor_shipping: 'ارسال توسط فروشنده', in_person_pickup: 'تحویل حضوری' };

/** Marketplace buy box: the best offer is selected by default (catalog order: in stock, cheapest,
 *  platform first); the customer can pick another seller. The parent adds `offer_id` to the cart. */
export default function BuyBox({ productId, onSelect }: { productId: number; onSelect: (o: PublicOffer | null) => void }) {
  const [offers, setOffers] = useState<PublicOffer[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    api<PublicOffer[]>(`/catalog/products/${productId}/offers`, { auth: false })
      .then((rows) => { setOffers(rows || []); if (rows?.length) { setSel(rows[0].id); onSelect(rows[0]); } else onSelect(null); })
      .catch(() => onSelect(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [productId]);
  if (!offers.length) return null;
  const cur = offers.find((o) => o.id === sel) || offers[0];
  const others = offers.filter((o) => o.id !== cur.id);
  // Public vendor identity only: name, logo, city (Phase 2a).
  const vendorLink = (o: PublicOffer) => (o.vendor.kind === 'platform'
    ? <strong>{o.vendor.name_fa}</strong>
    : (
      <span className="buybox-vendor">
        {o.vendor.logo_url && <img src={o.vendor.logo_url} alt="" width={24} height={24} loading="lazy" decoding="async" />}
        <Link href={`/vendors/${o.vendor.slug}`} style={{ textDecoration: 'underline' }}><strong>{o.vendor.name_fa}</strong></Link>
        {o.vendor.city && <small className="muted">({o.vendor.city})</small>}
      </span>
    ));
  return (
    <div className="card stack buybox" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span>فروشنده: {vendorLink(cur)}</span>
        <span className={`badge ${cur.in_stock ? 'ok' : 'danger'}`}>{cur.in_stock ? 'موجود' : 'ناموجود'}</span>
      </div>
      <div className="muted" style={{ fontSize: 'var(--text-sm)' }}>{cur.fulfillment_modes.map((m) => MODE_FA[m] || m).join(' · ')}</div>
      {others.length > 0 && (
        <>
          <button type="button" className="btn secondary sm" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? 'بستن' : `${others.length.toLocaleString('fa-IR')} فروشندهٔ دیگر`}
          </button>
          {open && (
            <ul className="stack" style={{ listStyle: 'none', margin: 0, padding: 0, gap: 6 }}>
              {others.map((o) => (
                <li key={o.id} className="row" style={{ justifyContent: 'space-between', borderTop: '1px solid var(--color-border)', paddingTop: 6 }}>
                  <span>{vendorLink(o)}<div className="muted" style={{ fontSize: 12 }}>{o.fulfillment_modes.map((m) => MODE_FA[m] || m).join(' · ')}</div></span>
                  <span className="row" style={{ gap: 8 }}>
                    <span className="price">{formatToman(o.price_toman)} تومان</span>
                    <button type="button" className="btn sm" disabled={!o.in_stock} onClick={() => { setSel(o.id); onSelect(o); setOpen(false); }}>
                      {o.in_stock ? 'انتخاب' : 'ناموجود'}
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
