'use client';
import { Suspense, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';
import { t, formatToman, formatJalali } from '@/lib/i18n';
import EmptyState from '@/components/ui/EmptyState';
import { useToast } from '@/context/ToastContext';
import { ORDER_STATUS_FA, normalizeOrderStatus, orderStatusTone, statusLabel } from '@/lib/account';
import PayAgain from '@/components/account/PayAgain';

type Order = {
  id: number; status: string; total_toman: number; tracking_code?: string | null;
  warranty_note: string; created_at: string; items: { name_fa: string; qty: number }[];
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

function OrdersInner() {
  const sp = useSearchParams();
  const toast = useToast();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [err, setErr] = useState('');
  const [filter, setFilter] = useState('all');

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
    return orders.filter((o) => f.match!.includes(normalizeOrderStatus(o.status)));
  }, [orders, filter]);

  if (err) return <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>;
  if (!orders) return <div className="stack">{[1, 2].map((i) => <div key={i} className="card skeleton" style={{ height: 120 }} />)}</div>;
  if (!orders.length) {
    return (
      <EmptyState
        art="orders"
        title={t.account.no_orders}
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
          <button key={f.key} type="button" className={`chip ${filter === f.key ? 'active' : ''}`} onClick={() => setFilter(f.key)}>
            {f.label}
          </button>
        ))}
      </div>
      {visible.map((o) => (
        <article key={o.id} className="card stack">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>#{o.id}</strong>
            <span className={`badge ${orderStatusTone(o.status)}`}>{statusLabel(ORDER_STATUS_FA, o.status)}</span>
          </div>
          <div className="muted">{formatJalali(o.created_at)}</div>
          <div className="price">{formatToman(o.total_toman)} {t.shop.toman}</div>
          <div><span className="muted">{t.account.tracking}:</span> {o.tracking_code || '—'}</div>
          {o.warranty_note ? <div><span className="muted">{t.account.warranty}:</span> {o.warranty_note}</div> : null}
          <ul style={{ margin: 0 }}>{o.items.map((i, idx) => <li key={idx}>{i.name_fa} × {i.qty}</li>)}</ul>
          <PayAgain order={o} compact />
          <div className="row">
            <Link className="btn sm" href={`/account/orders/${o.id}`}>جزئیات سفارش</Link>
          </div>
        </article>
      ))}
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
