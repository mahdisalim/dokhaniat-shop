'use client';
import { bev } from '@/lib/brand';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { isPriceOnRequest, canAddToCart, purchaseMode } from '@/lib/pricing';
import { formatToman, t } from '@/lib/i18n';
import { stockView, type PublicStock } from '@/lib/stock';
import { useToast } from '@/context/ToastContext';
import EmptyState from '@/components/ui/EmptyState';
import { productHref } from '@/lib/productHref';

type W = { id: number; product_id: number };
type P = { id: number; name_fa: string; price_toman: number; price_on_request?: boolean; image_path?: string | null } & PublicStock;

export default function WishlistPanel() {
  const toast = useToast();
  const [items, setItems] = useState<{ w: W; p?: P }[] | null>(null);

  useEffect(() => {
    (async () => {
      const ws = await api<W[]>('/orders/wishlist');
      const out = [];
      for (const w of ws) {
        try { out.push({ w, p: await api<P>(`/catalog/products/${w.product_id}`, { auth: false }) }); }
        catch { out.push({ w }); }
      }
      setItems(out);
    })().catch(() => setItems([]));
  }, []);

  async function remove(pid: number) {
    await api(`/orders/wishlist/${pid}`, { method: 'DELETE' });
    setItems((xs) => (xs || []).filter((x) => x.w.product_id !== pid));
    window.dispatchEvent(new Event(bev('wishlist')));
    toast.push('از علاقه‌مندی‌ها حذف شد', 'ok');
  }

  async function addToCart(pid: number) {
    try {
      await api('/orders/cart/items', { method: 'POST', body: JSON.stringify({ product_id: pid, qty: 1 }) });
      window.dispatchEvent(new Event(bev('cart')));
      toast.push('به سبد اضافه شد', 'ok');
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    }
  }

  if (!items) return <div className="card skeleton" style={{ height: 180 }} />;
  if (!items.length) {
    return (
      <EmptyState
        image="/images/placeholders/empty-orders.png"
        title="لیست علاقه‌مندی‌ها خالی است"
        body="محصولاتی که دوست دارید را با نماد ♡ ذخیره کنید."
        actionHref="/shop"
        actionLabel={t.shop.title}
      />
    );
  }

  return (
    <div className="grid grid-3">
      {items.map(({ w, p }) => (
        <div key={w.id} className="card stack">
          {p ? (
            <>
              <Link href={productHref(p)}>
                <img src={p.image_path || '/images/placeholders/product-demo.png'} alt="" style={{ width: '100%', borderRadius: 12 }} />
              </Link>
              <strong>{p.name_fa}</strong>
              <div className="price">{isPriceOnRequest(p) ? t.shop.call_for_price : `${formatToman(p.price_toman)} ${t.shop.toman}`}</div>
              <div className="row">
                {purchaseMode(p) === 'purchase'
                  ? <button type="button" className="btn sm" onClick={() => addToCart(p.id)}>افزودن به سبد</button>
                  : purchaseMode(p) === 'call'
                    ? <Link className="btn sm" href="/consult">درخواست مشاوره</Link>
                    : <span className={`badge stock ${stockView(p).className}`}>{stockView(p).label}</span>}
                <Link className="btn secondary sm" href={productHref(p)}>مشاهده</Link>
                <button type="button" className="btn secondary sm" onClick={() => remove(p.id)}>حذف</button>
              </div>
            </>
          ) : <span className="muted">#{w.product_id}</span>}
        </div>
      ))}
    </div>
  );
}
