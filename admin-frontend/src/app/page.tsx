'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { t, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type CatStats = { products: number; active_products: number; categories: number; pending_reviews: number; low_stock: number };
type OrdStats = { orders_total: number; orders_paid: number; orders_pending_acceptance?: number; revenue_toman: number; revenue_by_day: { day: string; total: number }[]; recent: { id: number; status: string; total_toman: number }[] };

function faDigits(n: number | string) {
  return String(n).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}
function dayLabel(iso: string) {
  const part = (iso || '').slice(5) || iso;
  return faDigits(part);
}

export default function AdminDashboard() {
  const { auth, ready } = useRequireAdmin();
  const toast = useToast();
  const [cStats, setCStats] = useState<CatStats | null>(null);
  const [oStats, setOStats] = useState<OrdStats | null>(null);

  async function refresh() {
    try {
      const [cs, os] = await Promise.all([
        api<CatStats>('/catalog/admin/stats'),
        api<OrdStats>('/orders/admin/stats'),
      ]);
      setCStats(cs); setOStats(os);
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    }
  }

  useEffect(() => { if (ready) refresh(); }, [ready]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ready) return <p className="muted">در حال بررسی دسترسی…</p>;

  const maxRev = Math.max(1, ...(oStats?.revenue_by_day || []).map((d) => d.total), 1);

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>{t.admin.title}</h1>
      <p className="muted">سلام {auth?.full_name || 'ادمین'} — خلاصه وضعیت فروشگاه</p>

      <div className="grid grid-3">
        <div className="card stack"><div className="muted">محصولات فعال</div><strong style={{ fontSize: 28 }}>{cStats?.active_products ?? '—'}</strong></div>
        <div className="card stack"><div className="muted">سفارش‌های پرداخت‌شده</div><strong style={{ fontSize: 28 }}>{oStats?.orders_paid ?? '—'}</strong></div>
        <div className="card stack"><div className="muted">درآمد</div><strong style={{ fontSize: 22 }}>{formatToman(oStats?.revenue_toman || 0)}</strong></div>
        <Link href="/orders?status=pending" className="card stack">
          <div className="muted">در انتظار پذیرش</div>
          <strong style={{ fontSize: 28 }}>{oStats?.orders_pending_acceptance ?? '—'}</strong>
        </Link>
        <Link href="/reviews" className="card stack"><div className="muted">نظرات در انتظار</div><strong style={{ fontSize: 28 }}>{cStats?.pending_reviews ?? '—'}</strong></Link>
        <Link href="/alerts" className="card stack"><div className="muted">کم‌موجودی</div><strong style={{ fontSize: 28 }}>{cStats?.low_stock ?? '—'}</strong></Link>
        <Link href="/categories" className="card stack"><div className="muted">دسته‌ها</div><strong style={{ fontSize: 28 }}>{cStats?.categories ?? '—'}</strong></Link>
      </div>

      <section className="card stack">
        <strong>اقدامات سریع</strong>
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          <Link className="btn sm" href="/products/new">افزودن محصول</Link>
          <Link className="btn sm secondary" href="/categories">بخش‌ها</Link>
          <Link className="btn sm secondary" href="/orders">سفارش‌ها</Link>
          <Link className="btn sm secondary" href="/consultations">مشاوره‌ها</Link>
          <Link className="btn sm secondary" href="/alerts">کم‌موجودی</Link>
          <Link className="btn sm secondary" href="/reviews">نظرات</Link>
        </div>
      </section>

      <div className="card stack chart-wrap">
        <div className="row" style={{ justifyContent: 'space-between', alignItems: 'baseline' }}>
          <strong>درآمد ۱۴ روز اخیر</strong>
          <span className="muted" style={{ fontSize: 12 }}>حداکثر: {formatToman(maxRev)}</span>
        </div>
        <div className="chart-y">
          <span>{formatToman(maxRev)}</span>
          <span>{formatToman(0)}</span>
        </div>
        <div className="chart-bars-row" role="img" aria-label="نمودار درآمد ۱۴ روز">
          {(oStats?.revenue_by_day || []).map((d) => {
            const pct = maxRev > 0 ? Math.round((d.total / maxRev) * 100) : 0;
            const h = d.total > 0 ? Math.max(8, pct) : 2;
            return (
              <div key={d.day} className="chart-bar">
                <div className="chart-tooltip">{dayLabel(d.day)} — {formatToman(d.total)}</div>
                <div className={`chart-bar-fill${d.total > 0 ? '' : ' is-zero'}`} style={{ height: `${h}%` }} />
              </div>
            );
          })}
        </div>
        <div className="chart-labels">
          {(oStats?.revenue_by_day || []).map((d) => (
            <span key={d.day}>{dayLabel(d.day)}</span>
          ))}
        </div>
        {!oStats?.revenue_by_day?.length && <p className="muted">هنوز داده‌ای نیست</p>}
      </div>

    </div>
  );
}