'use client';
import { Fragment, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { api, ensureAccessToken } from '@/lib/api';
import { formatToman, t } from '@/lib/i18n';
import { storefrontName } from '@/lib/display';
import { getGuestToken, setGuestToken, guestHeaders } from '@/lib/guest';
import { useToast } from '@/context/ToastContext';
import { canAddToCart, isPriceOnRequest, purchaseMode } from '@/lib/pricing';
import { cardImageSrc, type MediaImage } from '@/lib/media';
import { productHref } from '@/lib/productHref';
import type { ProductCardData } from '@/components/ui/ProductCard';

type FbtProduct = ProductCardData & {
  image_original_path?: string | null;
  images?: MediaImage[] | null;
};

function consultHref(ids: number[]): string {
  return `/consult?products=${ids.join(',')}`;
}

export default function FbtBundle({ productId }: { productId: number }) {
  const toast = useToast();
  const [items, setItems] = useState<FbtProduct[]>([]);
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');

  useEffect(() => {
    (async () => {
      try {
        const fbt = await api<{ product_ids: number[]; source: string }>(`/orders/public/fbt/${productId}`, { auth: false });
        let ids = fbt.product_ids || [];
        if (ids.length < 2) {
          const related = await api<FbtProduct[]>(`/catalog/products/${productId}/related`, { auth: false });
          ids = related.map((r) => r.id).slice(0, 4);
        }
        if (ids.length) {
          const batch = await api<FbtProduct[]>(`/catalog/products/batch?ids=${ids.join(',')}`, { auth: false });
          setItems(batch);
          const c: Record<number, boolean> = {};
          batch.forEach((p) => { c[p.id] = true; });
          setChecked(c);
        }
      } catch { /* ignore */ }
      finally { setReady(true); }
    })();
  }, [productId]);

  const selected = useMemo(() => items.filter((p) => checked[p.id]), [items, checked]);
  const purchasable = selected.filter((p) => canAddToCart(p));
  const callItems = selected.filter((p) => isPriceOnRequest(p));
  const total = purchasable.reduce((s, p) => s + (p.price_toman || 0), 0);
  const allCall = selected.length > 0 && callItems.length === selected.length;
  const mixed = purchasable.length > 0 && callItems.length > 0;

  async function addPurchasableToCart(products: FbtProduct[]) {
    const buyable = products.filter((p) => canAddToCart(p));
    if (!buyable.length) return 0;
    const authed = !!(await ensureAccessToken());
    let token = getGuestToken();
    if (!authed && !token) {
      const g = await api<{ guest_token: string }>('/orders/guest/cart', { method: 'POST', auth: false });
      token = g.guest_token; setGuestToken(token);
    }
    for (const p of buyable) {
      if (authed) {
        await api('/orders/cart/items', { method: 'POST', body: JSON.stringify({ product_id: p.id, qty: 1 }) });
      } else {
        await api('/orders/guest/cart/items', {
          method: 'POST', auth: false, headers: guestHeaders(),
          body: JSON.stringify({ product_id: p.id, qty: 1 }),
        });
      }
    }
    return buyable.length;
  }

  async function addAllPriced() {
    if (!purchasable.length) return;
    setBusy(true);
    setNote('');
    try {
      const n = await addPurchasableToCart(purchasable);
      if (mixed) {
        const msg = 'موارد دارای قیمت به سبد اضافه شد. برای بقیهٔ این مجموعه نیاز به مشاوره است.';
        setNote(msg);
        toast.push(msg, 'ok');
      } else if (n) {
        toast.push('مجموعه به سبد اضافه شد', 'ok');
      }
    } finally {
      setBusy(false);
    }
  }

  if (!ready) return <div aria-hidden style={{ minHeight: 160 }} />;
  if (!items.length) return null;

  return (
    <section className="stack card fbt-bundle">
      <strong>معمولاً با هم خریداری می‌شوند</strong>
      <div className="fbt-row">
        {items.map((p, i) => {
          const mode = purchaseMode(p);
          const img = cardImageSrc(p.images?.[0] || { path: p.image_path || '', original_path: p.image_original_path });
          const name = storefrontName(p.name_fa);
          const priceLabel = mode === 'call' ? t.shop.call_for_price : formatToman(p.price_toman);
          return (
            <Fragment key={p.id}>
              {i > 0 && <span className="fbt-plus" aria-hidden="true">+</span>}
              <article className={`fbt-card${checked[p.id] ? ' is-checked' : ''}`}>
                <label className="fbt-card-inner">
                  <input
                    type="checkbox"
                    checked={!!checked[p.id]}
                    onChange={(e) => setChecked({ ...checked, [p.id]: e.target.checked })}
                  />
                  <span className="fbt-thumb">
                    <img src={img} alt="" width={200} height={200} />
                  </span>
                  <span className="fbt-name ellipsis-2">{name}</span>
                  <span className={`fbt-price${mode === 'call' ? ' is-call' : ''}`}>{priceLabel}{mode !== 'call' ? <span className="toman"> {t.shop.toman}</span> : null}</span>
                </label>
                <Link href={productHref(p)} className="fbt-open">مشاهده</Link>
              </article>
            </Fragment>
          );
        })}
      </div>
      <div className="fbt-cta">
        {selected.length === 0 && (
          <p className="muted" style={{ margin: 0 }}>حداقل یک محصول را انتخاب کنید.</p>
        )}
        {selected.length > 0 && allCall && (
          <Link className="btn" href={consultHref(callItems.map((p) => p.id))}>
            درخواست مشاوره برای این مجموعه
          </Link>
        )}
        {selected.length > 0 && !allCall && purchasable.length > 0 && (
          <div className="fbt-cta-row">
            <strong className="fbt-total">{formatToman(total)} <span className="toman">{t.shop.toman}</span></strong>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => addAllPriced().catch((e) => toast.push(String(e.message || e), 'danger'))}
            >
              {mixed ? 'افزودن به سبد' : 'افزودن همه به سبد'}
            </button>
          </div>
        )}
        {mixed && (
          <p className="fbt-note">
            برخی از موارد انتخاب‌شده «{t.shop.call_for_price}» هستند و به سبد اضافه نمی‌شوند.{' '}
            <Link href={consultHref(callItems.map((p) => p.id))}>درخواست مشاوره برای این موارد</Link>
          </p>
        )}
        {note && !mixed && <p className="fbt-note">{note}</p>}
        {note && mixed && <p className="fbt-note">{note}</p>}
      </div>
    </section>
  );
}
