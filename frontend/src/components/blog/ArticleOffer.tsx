'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { addRetailItem } from '@/lib/addRetailItem';
import { formatToman } from '@/lib/i18n';
import { useCartUI } from '@/context/CartUIContext';
import type { PublicOffer } from '@/components/shop/BuyBox';
export default function ArticleOffer({ productId }: { productId: number }) {
  const [offer, setOffer] = useState<PublicOffer | null>(),
    [busy, setBusy] = useState(false),
    [msg, setMsg] = useState('');
  const cart = useCartUI();
  useEffect(() => {
    let active = true;
    setOffer(undefined);
    api<PublicOffer[]>('/catalog/products/' + productId + '/offers', {
      auth: false,
    })
      .then((rows) => {
        if (active)
          setOffer(
            rows.find((r) => r.in_stock && Number(r.price_toman) > 0) || null,
          );
      })
      .catch(() => {
        if (active) setOffer(null);
      });
    return () => {
      active = false;
    };
  }, [productId]);
  async function add() {
    if (!offer) return;
    setBusy(true);
    try {
      await addRetailItem(productId, offer.id);
      setMsg('به سبد اضافه شد');
      cart.setOpen(true);
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="row">
      <span>
        {offer === undefined
          ? 'در حال بررسی موجودی'
          : offer
            ? formatToman(offer.price_toman!) + ' تومان'
            : 'ناموجود'}
      </span>
      {offer && (
        <button className="btn secondary" onClick={add} disabled={busy}>
          افزودن به سبد
        </button>
      )}
      <span role="status">{msg}</span>
    </div>
  );
}
