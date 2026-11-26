'use client';
import { BRAND } from '@/lib/brand';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api, validateSession, Me } from '@/lib/api';
import { formatJalali, formatToman, t } from '@/lib/i18n';
import { listRecentViews, ORDER_STATUS_FA, orderStatusTone, statusLabel } from '@/lib/account';

type Order = { id: number; status: string; total_toman: number; created_at: string; tracking_code?: string | null };

export default function AccountOverviewPage() {
  const [me, setMe] = useState<Me | null>(null);
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [wishCount, setWishCount] = useState(0);
  const [addrCount, setAddrCount] = useState(0);
  const [consultCount, setConsultCount] = useState(0);
  const [quoteBadge, setQuoteBadge] = useState(0);
  const [quoteCount, setQuoteCount] = useState(0);
  const [recentCount, setRecentCount] = useState(0);

  useEffect(() => {
    validateSession().then((session) => { if (!session) return;
    api<Me>('/auth/me').then(setMe).catch(() => {});
    api<Order[]>('/orders/orders/mine').then((rows) => setOrders(rows || [])).catch(() => setOrders([]));
    api<unknown[]>('/orders/wishlist').then((w) => setWishCount(Array.isArray(w) ? w.length : 0)).catch(() => {});
    api<unknown[]>('/orders/addresses').then((a) => setAddrCount(Array.isArray(a) ? a.length : 0)).catch(() => {});
    api<unknown[]>('/orders/consultations/mine').then((c) => setConsultCount(Array.isArray(c) ? c.length : 0)).catch(() => {});
    api<{ items: unknown[]; badge: number }>('/orders/quotes/mine').then((d) => { setQuoteCount(Array.isArray(d.items) ? d.items.length : 0); setQuoteBadge(d.badge || 0); }).catch(() => {});
    setRecentCount(listRecentViews().length);
    });
  }, []);

  const latest = (orders || []).slice(0, 3);

  return (
    <div className="stack fade-up">
      <header className="account-page-head">
        <h1 style={{ margin: 0 }}>سلام{me?.full_name ? ` ${me.full_name}` : ''}</h1>
        <p className="muted" style={{ margin: 0 }}>پیشخوان حساب شما در فروشگاه {BRAND.name}</p>
      </header>
      <div className="account-stats">
        <Link href="/account/orders" className="card account-stat">
          <span className="muted">سفارش‌ها</span>
          <strong>{orders ? orders.length : '…'}</strong>
        </Link>
        <Link href="/account/wishlist" className="card account-stat">
          <span className="muted">علاقه‌مندی‌ها</span>
          <strong>{wishCount}</strong>
        </Link>
        <Link href="/account/addresses" className="card account-stat">
          <span className="muted">آدرس‌ها</span>
          <strong>{addrCount}</strong>
        </Link>
        <Link href="/account/consultations" className="card account-stat">
          <span className="muted">درخواست‌ها</span>
          <strong>{consultCount}</strong>
        </Link>
        <Link href="/account/quotes" className="card account-stat">
          <span className="muted">پیش‌فاکتورها {quoteBadge > 0 ? <span className="badge trust">{quoteBadge}</span> : null}</span>
          <strong>{quoteCount}</strong>
        </Link>
        <Link href="/account/recent" className="card account-stat">
          <span className="muted">بازدیدهای اخیر</span>
          <strong>{recentCount}</strong>
        </Link>
      </div>
      <section className="card stack">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h2 className="account-section-title">آخرین سفارش‌ها</h2>
          <Link href="/account/orders">همه سفارش‌ها</Link>
        </div>
        {!orders && <div className="skeleton" style={{ height: 80 }} />}
        {orders && !latest.length && <p className="muted" style={{ margin: 0 }}>{t.account.no_orders}</p>}
        {latest.map((o) => (
          <Link key={o.id} href={`/account/orders/${o.id}`} className="account-order-row">
            <strong>#{o.id}</strong>
            <span className={`badge ${orderStatusTone(o.status)}`}>{statusLabel(ORDER_STATUS_FA, o.status)}</span>
            <span className="muted">{formatJalali(o.created_at)}</span>
            <span className="price">{formatToman(o.total_toman)} {t.shop.toman}</span>
          </Link>
        ))}
      </section>
    </div>
  );
}
