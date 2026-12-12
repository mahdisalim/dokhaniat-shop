'use client';
import Link from 'next/link';
import { Suspense, useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, loadAuth, validateSession } from '@/lib/api';
import NotifyMe from '@/components/shop/NotifyMe';
import { loginRequiredPath } from '@/lib/loginRequired';
import { t, formatToman } from '@/lib/i18n';
import { toFaDigits } from '@/lib/display';
import EmptyState from '@/components/ui/EmptyState';
import { useToast } from '@/context/ToastContext';
import { FEATURES } from '@/lib/features';
import WholesaleCart from '@/components/shop/WholesaleCart';
import type { DeliveryOptions } from '@/lib/delivery';
import CartFitWarnings from '@/components/taste/CartFitWarnings';
import { type TastePlacements } from '@/lib/tastePlacements';

type Notice = { code: string; message_fa: string; old_price_toman?: number; new_price_toman?: number; available?: number };
type CartItem = {
  product_id: number; name_fa: string; sku?: string; qty: number; unit_price_toman: number; vendor_name_fa?: string;
  unavailable?: boolean; notices?: Notice[]; old_price_toman?: number | null; available?: number | null;
};

type Cart = {
  items: CartItem[];
  total_toman: number;
  changes_summary?: Notice[] | { message_fa: string; name_fa?: string; product_id?: number }[];
  checkout_blocked?: boolean;
  has_changes?: boolean;
};

// #18: reserve the page height so the footer does not jump when the cart loads.
export default function CartPage() {
  return <div className="page-min"><Suspense fallback={<div className="card skeleton" style={{ height: 220 }} />}>
    <CartWithChannels />
  </Suspense></div>;
}

function CartWithChannels() {
  const search = useSearchParams();
  const wholesale = FEATURES.wholesale && search.get('channel') === 'wholesale';
  const [counts, setCounts] = useState<{ retail: number; wholesale: number } | null>(null);
  useEffect(() => {
    if (!FEATURES.wholesale || !loadAuth()) return;
    Promise.all([
      api<{ item_count: number }>('/orders/cart'),
      api<{ item_count: number }>('/orders/cart?channel=wholesale'),
      api<{ blocked_by_admin: boolean; items: { status: string }[] }>('/orders/wholesale/access'),
    ]).then(([retail, wholesale, access]) => {
      const approved = !access.blocked_by_admin && access.items.some((item) => item.status === 'approved');
      if (approved || wholesale.item_count) setCounts({ retail: retail.item_count, wholesale: wholesale.item_count });
    }).catch(() => {});
  }, [wholesale]);

  return <>
    {(counts || wholesale) && <nav className="row" aria-label="سبدهای خرید">
      <Link className="btn secondary" href="/cart" aria-current={!wholesale ? 'page' : undefined}>
        سبد خرده {counts && `(${counts.retail.toLocaleString('fa-IR')})`}
      </Link>
      <Link className="btn secondary" href="/cart?channel=wholesale" aria-current={wholesale ? 'page' : undefined}>
        سبد عمده {counts && `(${counts.wholesale.toLocaleString('fa-IR')})`}
      </Link>
    </nav>}
    {wholesale ? <WholesaleCart /> : <CartView />}
  </>;
}

function CartView() {
  const router = useRouter();
  const toast = useToast();
  const [cart, setCart] = useState<Cart | null>(null);
  const [guest, setGuest] = useState(false);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [notifyFor, setNotifyFor] = useState<number | null>(null);
  const [clubBenefits, setClubBenefits] = useState<DeliveryOptions['club'] | null>(null);
  const [tastePlacements, setTastePlacements] = useState<TastePlacements>();
  const acked = useRef(false);

  async function refresh() {
    const c = await api<Cart>('/orders/cart');
    setCart(c);
    return c;
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) {
        setGuest(true);
        setCart({ items: [], total_toman: 0 });
        return;
      }
      refresh().catch((e) => { if (!cancelled) setErr(String(e.message || e)); });
    })();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!FEATURES.hookahBuilder) return;
    let cancelled = false;
    api<{ site?: { taste_placements?: TastePlacements } }>('/catalog/site', { auth: false })
      .then((result) => { if (!cancelled) setTastePlacements(result?.site?.taste_placements); })
      .catch(() => { if (!cancelled) setTastePlacements(undefined); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setClubBenefits(null);
    if (!FEATURES.club || guest || !cart?.items.length) return () => { cancelled = true; };
    api<DeliveryOptions>('/orders/checkout/delivery-options', {
      method: 'POST', body: JSON.stringify({ channel: 'retail' }),
    }).then((result) => {
      if (!cancelled && result.club?.enabled) setClubBenefits(result.club);
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [cart, guest]);

  useEffect(() => {
    if (!cart?.has_changes || acked.current) return;
    acked.current = true;
    api<Cart>('/orders/cart/ack', { method: 'POST' }).then((c) => {
      // Keep the banner for this visit; server has recorded the ack so later GETs (header) won't resurrect it.
      setCart((prev) => prev ? { ...c, has_changes: prev.has_changes, changes_summary: prev.changes_summary, items: prev.items.map((it) => {
        const fresh = c.items.find((x) => x.product_id === it.product_id);
        return fresh ? { ...fresh, notices: it.notices, old_price_toman: it.old_price_toman } : it;
      }) } : c);
    }).catch(() => {});
  }, [cart?.has_changes]);

  async function remove(pid: number) {
    await api(`/orders/cart/items/${pid}`, { method: 'DELETE' });
    await refresh();
    toast.push('حذف شد', 'ok');
  }

  async function setQty(pid: number, qty: number) {
    if (qty < 1) return;
    try {
      const c = await api<Cart>(`/orders/cart/items/${pid}`, { method: 'PATCH', body: JSON.stringify({ qty }) });
      setCart(c);
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
      refresh().catch(() => {});
    }
  }


  if (!cart && !err) return <div className="card skeleton" style={{ height: 220 }} aria-busy="true" />;
  if (err && !cart) return <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>;
  if (guest || (cart && !cart.items.length)) {
    return (
      <div className="stack fade-up">
        <h1 style={{ margin: 0 }}>{t.cart.title}</h1>
        <EmptyState
          art="cart"
          title={t.cart.empty}
          body={guest
            ? 'برای افزودن محصول و ادامه خرید وارد حساب شوید.'
            : 'از فروشگاه محصول اضافه کنید تا اینجا نمایش داده شود.'}
          actionHref={guest ? '/login' : '/shop'}
          actionLabel={guest ? t.nav.login : t.shop.title}
        />
      </div>
    );
  }

  const summary = cart!.changes_summary || [];
  const blocked = !!cart!.checkout_blocked;
  const clubLines = !!clubBenefits?.enabled && (
    (clubBenefits.member_discount_toman || 0) > 0 ||
    (clubBenefits.platform_shipping_discount_toman || 0) > 0 ||
    (clubBenefits.points_estimate || 0) > 0
  );

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>{t.cart.title}</h1>
      {!!summary.length && (
        <div className="card stack" role="status" style={{ borderColor: 'var(--accent, #c2410c)' }}>
          <strong>سبد خرید شما به‌روز شد</strong>
          <ul style={{ margin: 0 }}>
            {summary.map((ch, i) => (
              <li key={i}>{(ch as any).name_fa ? `${(ch as any).name_fa}: ` : ''}{ch.message_fa}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="card table-wrap">
        <table className="table">
          <thead><tr><th>محصول</th><th>تعداد</th><th>قیمت</th><th></th></tr></thead>
          <tbody>
            {cart!.items.map((i) => {
              const max = i.available != null ? i.available : undefined;
              return (
                <tr key={i.product_id} style={i.unavailable ? { opacity: 0.85 } : undefined}>
                  <td>
                    <div>{i.name_fa}</div>
                    {i.vendor_name_fa ? <div className="muted" style={{ fontSize: 'var(--text-sm)' }}>فروشنده: {i.vendor_name_fa}</div> : null}
                    {i.unavailable && <div className="badge stock out">ناموجود شد</div>}
                    {(i.notices || []).filter((n) => n.code !== 'unavailable').map((n) => (
                      <div key={n.code} className="muted" style={{ fontSize: 13 }}>{n.message_fa}</div>
                    ))}
                  </td>
                  <td>
                    {i.unavailable ? toFaDigits(i.qty) : (
                      <div className="row" style={{ gap: 4 }}>
                        <button type="button" className="btn ghost sm" aria-label="کم کردن تعداد" onClick={() => setQty(i.product_id, i.qty - 1)} disabled={i.qty <= 1}>−</button>
                        <span aria-live="polite">{toFaDigits(i.qty)}</span>
                        <button type="button" className="btn ghost sm" aria-label="افزایش تعداد" onClick={() => setQty(i.product_id, i.qty + 1)} disabled={max != null && i.qty >= max}>+</button>
                      </div>
                    )}
                  </td>
                  <td>
                    {i.old_price_toman != null && i.old_price_toman !== i.unit_price_toman && (
                      <div className="muted" style={{ textDecoration: 'line-through' }}>{formatToman(i.old_price_toman * i.qty)} {t.shop.toman}</div>
                    )}
                    {i.unavailable ? '—' : <>{formatToman(i.unit_price_toman * i.qty)} {t.shop.toman}</>}
                  </td>
                  <td>
                    <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                      <button className="btn danger sm" onClick={() => remove(i.product_id)}>{t.cart.remove}</button>
                      {i.unavailable && (
                        notifyFor === i.product_id ? (
                          <NotifyMe productId={i.product_id} compact />
                        ) : (
                          <button type="button" className="btn secondary sm" onClick={() => setNotifyFor(i.product_id)}>خبرم کن</button>
                        )
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <CartFitWarnings items={cart!.items.map(({ product_id, qty }) => ({ product_id, qty }))} placements={tastePlacements} />
      {clubLines && <section className="card stack" aria-label="مزایای باشگاه">
        <strong>مزایای باشگاه</strong>
        {(clubBenefits?.member_discount_toman || 0) > 0 ? <div>تخفیف قیمت اعضا: {formatToman(clubBenefits!.member_discount_toman!)} تومان</div> : null}
        {(clubBenefits?.platform_shipping_discount_toman || 0) > 0 ? <div>تخفیف ارسال: {formatToman(clubBenefits!.platform_shipping_discount_toman!)} تومان</div> : null}
        {(clubBenefits?.points_estimate || 0) > 0 ? <div>برآورد امتیاز این سفارش پس از تحویل: {clubBenefits!.points_estimate!.toLocaleString('fa-IR')}</div> : null}
      </section>}
      <div className="card stack cart-sticky-checkout">
        {blocked && <div role="alert" style={{ color: 'var(--color-danger)' }}>سبد شامل کالای ناموجود است. ابتدا آن را حذف کنید.</div>}
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>{t.cart.total}</strong>
          <span className="price">{formatToman(cart!.total_toman)} {t.shop.toman}</span>
        </div>
        <button
          className="btn lg block"
          onClick={() => router.push(loadAuth() ? '/checkout' : loginRequiredPath('/checkout', 'checkout'))}
          disabled={busy || blocked}
        >{t.cart.checkout}</button>
      </div>
    </div>
  );
}
