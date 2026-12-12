'use client';
import { Suspense, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';
import { t, formatToman, formatJalali } from '@/lib/i18n';
import EmptyState from '@/components/ui/EmptyState';
import { useToast } from '@/context/ToastContext';
import { normalizeOrderStatus } from '@/lib/account';
import StatusChip from '@/components/account/StatusChip';
import PayAgain, { isUnpaid } from '@/components/account/PayAgain';
import { shipmentSummary } from '@/lib/order-status';
import { cardImageSrc } from '@/lib/media';
import type { ProductCardData } from '@/components/ui/ProductCard';
import type { Eligibility } from '@/lib/delivery';

type Order = {
  id: number; status: string; total_toman: number; tracking_code?: string | null;
  warranty_note: string; created_at: string; items: { product_id: number; name_fa: string; qty: number }[];
  channel?: string; vendor_orders?: { status: string; status_fa?: string }[];
  paid_at?: string | null; payment_expires_at?: string | null;
};

/** Phase 3a: the payment callback lands here with ?paid= / ?failed= (+ &refund=1 / &pending=1). */
function payResult(sp: URLSearchParams): { tone: 'ok' | 'bad'; text: string } | null {
  const paid = sp.get('paid'), failed = sp.get('failed');
  const n = (x: string) => Number(x).toLocaleString('fa-IR', { useGrouping: false });
  if (paid && sp.get('refund')) return { tone: 'bad', text: `پرداخت سفارش ${n(paid)} انجام شد، ولی این سفارش قبلاً پرداخت یا لغو شده بود. مبلغ به حساب شما بازگردانده می‌شود و پشتیبانی پیگیری می‌کند.` };
  if (paid && sp.get('pending')) return { tone: 'ok', text: `پرداخت سفارش ${n(paid)} موفق بود و ثبت آن در حال تکمیل است. چند دقیقه بعد وضعیت سفارش به‌روز می‌شود.` };
  if (paid) return { tone: 'ok', text: `پرداخت سفارش ${n(paid)} موفق بود.` };
  if (failed && sp.get('refund')) return { tone: 'bad', text: `پرداخت سفارش ${n(failed)} تأیید نشد. اگر مبلغی از حساب شما کم شده، طی ۷۲ ساعت توسط بانک برمی‌گردد.` };
  if (failed) return { tone: 'bad', text: `پرداخت سفارش ${n(failed)} ناموفق بود. اگر مهلت پرداخت تمام نشده، می‌توانید دوباره پرداخت کنید.` };
  return null;
}

const FILTERS: { key: string; label: string; match?: string[] }[] = [
  { key: 'all', label: 'همه' },
  { key: 'open', label: 'جاری', match: ['pending', 'accepted', 'preparing', 'packing', 'shipped'] },
  { key: 'done', label: 'تکمیل‌شده', match: ['delivered'] },
  { key: 'cancelled', label: 'لغوشده', match: ['cancelled', 'rejected'] },
];

const PAGE_SIZE = 6;

function OrderCard({ order }: { order: Order }) {
  const { id, items } = order;
  const href = `/account/orders/${id}`;
  const productId = items[0]?.product_id;
  const delivered = [order.status, ...(order.vendor_orders || []).map((shipment) => shipment.status)]
    .some((status) => normalizeOrderStatus(status) === 'delivered');
  const [product, setProduct] = useState<ProductCardData | null>(null);
  const [returnable, setReturnable] = useState(false);

  useEffect(() => {
    let current = true;
    if (productId) {
      api<ProductCardData>(`/catalog/products/${productId}`, { auth: false })
        .then((value) => { if (current) setProduct(value); }).catch(() => undefined);
    }
    if (delivered) {
      api<Eligibility>(`/orders/orders/${id}/return-eligibility`)
        .then((value) => { if (current) setReturnable(value.suborders.some((shipment) => shipment.eligible)); })
        .catch(() => undefined);
    }
    return () => { current = false; };
  }, [productId, delivered, id]);

  const status = shipmentSummary(order.vendor_orders || [], order.status);
  return (
    <article className="card stack order-list-card">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <Link className="order-list-link" href={href}>سفارش {id.toLocaleString('fa-IR')}</Link>
        {order.channel === 'wholesale' && <span className="badge trust">عمده</span>}
        <StatusChip status={status} />
      </div>
      <div className="muted">{formatJalali(order.created_at)}</div>
      <div className="price">{formatToman(order.total_toman)} {t.shop.toman}</div>
      {order.tracking_code && <div><span className="muted">{t.account.tracking}</span> {order.tracking_code}</div>}
      {order.warranty_note && <div><span className="muted">{t.account.warranty}</span> {order.warranty_note}</div>}
      {items.length > 0 && (
        <div className="row">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="order-list-thumbnail" src={cardImageSrc(product?.images?.[0] || product?.image_path)} width={48} height={48} alt="" loading="lazy" />
          <ul style={{ margin: 0 }}>{items.map((item, index) => <li key={index}>{item.name_fa} × {item.qty.toLocaleString('fa-IR')}</li>)}</ul>
        </div>
      )}
      <PayAgain order={order} compact />
      {returnable && !isUnpaid(order) && (
        <div className="row"><Link className="btn sm" href={`${href}#ret-title`}>ثبت مرجوعی</Link></div>
      )}
    </article>
  );
}

function OrdersInner() {
  const sp = useSearchParams();
  const toast = useToast();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [err, setErr] = useState('');
  const [filter, setFilter] = useState('all');
  const [limit, setLimit] = useState(PAGE_SIZE);

  const result = useMemo(() => payResult(new URLSearchParams(sp.toString())), [sp]);
  useEffect(() => {
    if (result) toast.push(result.text, result.tone === 'ok' ? 'ok' : 'danger');
  }, [result, toast]);

  useEffect(() => {
    api<Order[]>('/orders/orders/mine').then(setOrders).catch((e) => setErr(String(e.message || e)));
  }, []);

  const visible = useMemo(() => {
    if (!orders) return [];
    const f = FILTERS.find((x) => x.key === filter);
    if (!f || !f.match) return orders;
    return orders.filter((order) => f.match!.includes(normalizeOrderStatus(order.status)));
  }, [orders, filter]);

  if (err) return <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>;
  if (!orders) return <div className="stack">{[1, 2].map((i) => <div key={i} className="card skeleton" style={{ height: 120 }} />)}</div>;
  if (!orders.length) {
    return (
      <EmptyState
        art="orders"
        title={t.account.no_orders}
        titleAs="h1"
        body="پس از خرید، وضعیت، کد پیگیری و گارانتی اینجا دیده می‌شود."
        actionHref="/shop"
        actionLabel={t.shop.title}
      />
    );
  }

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>{t.account.orders}</h1>
      {result && <div className={`pay-result ${result.tone}`} role="status">{result.text}</div>}
      <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
        {FILTERS.map((f) => (
          <button key={f.key} type="button" className={`chip ${filter === f.key ? 'active' : ''}`} aria-pressed={filter === f.key} onClick={() => { setFilter(f.key); setLimit(PAGE_SIZE); }}>
            {f.label}
          </button>
        ))}
      </div>
      {visible.slice(0, limit).map((order) => <OrderCard key={order.id} order={order} />)}
      {visible.length > limit && (
        <button type="button" className="btn secondary" onClick={() => setLimit((value) => value + PAGE_SIZE)}>بیشتر</button>
      )}
      {!visible.length && <p className="muted">سفارشی در این گروه نیست.</p>}
    </div>
  );
}

export default function OrdersPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 180 }} />}>
      <OrdersInner />
    </Suspense>
  );
}
