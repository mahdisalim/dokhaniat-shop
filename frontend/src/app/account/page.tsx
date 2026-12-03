'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { formatJalali, formatToman } from '@/lib/i18n';
import { ORDER_STATUS_FA, orderStatusTone, statusLabel } from '@/lib/account';

type Order = { id: number; status: string; total_toman: number; created_at: string };
const closed = new Set(['delivered', 'cancelled', 'rejected', 'refunded']);
const links = [
  ['/account/orders', 'سفارش‌ها'], ['/account/addresses', 'آدرس‌ها'], ['/account/wishlist', 'علاقه‌مندی‌ها'],
  ['/account/profile', 'تنظیمات حساب'], ...(FEATURES.wholesale ? [['/account/wholesale', 'خرید عمدهٔ من']] : []),
  ['/account/support', 'پشتیبانی'],
];

export default function AccountOverviewPage() {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState('');
  function load() {
    setError('');
    api<Order[]>('/orders/orders/mine').then(setOrders).catch((err: Error) => setError(err.message));
  }
  useEffect(load, []);
  const current = orders?.find((order) => !closed.has(order.status));
  return <div className="stack">
    <h1>حساب من</h1>
    <section className="card stack" aria-label="سفارش جاری">
      {error && <><p role="alert">{error}</p><button className="btn secondary" onClick={load}>تلاش دوباره</button></>}
      {!orders && !error && <div className="skeleton" style={{ height: 110 }} />}
      {orders && (current ? <>
        <h2>سفارش جاری</h2>
        <span className={`badge ${orderStatusTone(current.status)}`}>{statusLabel(ORDER_STATUS_FA, current.status)}</span>
        <p>{formatJalali(current.created_at)} · {formatToman(current.total_toman)} تومان</p>
        <Link className="btn" href={`/account/orders/${current.id}`}>مشاهدهٔ سفارش</Link>
      </> : <>
        <h2>{orders.length ? 'سفارش جاری ندارید' : 'هنوز سفارشی ندارید'}</h2>
        <Link className="btn" href={orders.length ? '/account/orders' : '/shop'}>
          {orders.length ? 'مشاهدهٔ سفارش‌ها' : 'مشاهدهٔ کالاها'}
        </Link>
      </>)}
    </section>
    <nav className="card account-sidebar-nav" aria-label="بخش‌های حساب">
      {links.map(([href, label]) => <Link key={href} href={href}>{label}</Link>)}
    </nav>
  </div>;
}
