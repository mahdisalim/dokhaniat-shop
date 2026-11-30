'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { faNum, toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { formatJalali } from '@/lib/jalali-display';
import { Empty, Loading } from '@/components/States';

type Dash = {
  suborders: { open: number; awaiting_accept: number; by_status: Record<string, number> };
  offers: { total: number; active: number; out_of_stock: number };
  pending_returns: number; accept_due_at?: string; licence_expires_at?: string; payable_toman?: number;
  product_requests_pending: number; delivered_revenue_toman: number; core_reachable: boolean;
};

export default function Dashboard() {
  const { profile, loading, error } = useVendor({ needApproved: true });
  const [rating, setRating] = useState<number | null>(null);
  useEffect(() => {
    if (profile?.status === 'approved') vapi<{ score?: number } | null>('/me/score')
      .then((result) => setRating(result?.score ?? null)).catch(() => {});
  }, [profile?.status]);

  const [d, setD] = useState<Dash | null>(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    if (profile?.status !== 'approved') return;
    vapi<Dash>('/dashboard').then(setD).catch((e) => setErr((e as Error).message));
  }, [profile]);
  if (loading || !profile) return <><Msg kind="err" text={error} /><Loading /></>;
  const tasks = d ? [
    { show: d.suborders.awaiting_accept > 0, label: `پذیرش ${faNum(d.suborders.awaiting_accept)} سفارش`,
      href: '/orders?status=new', action: 'دیدن سفارش‌ها', due: d.accept_due_at },
    { show: d.pending_returns > 0, label: `بررسی ${faNum(d.pending_returns)} مرجوعی`,
      href: '/returns', action: 'دیدن مرجوعی‌ها' },
    { show: d.offers.out_of_stock > 0, label: `تکمیل موجودی ${faNum(d.offers.out_of_stock)} کالا`,
      href: '/offers?filter=out-of-stock', action: 'ویرایش موجودی' },
    { show: Boolean(d.licence_expires_at), label: 'تمدید مجوز',
      href: '/onboarding?step=licenses', action: 'دیدن مجوزها', due: d.licence_expires_at },
    { show: Boolean(d.payable_toman), label: `ماندهٔ قابل تسویه ${toman(d.payable_toman)}`,
      href: '/finance', action: 'دیدن وضعیت تسویه' },
  ].filter((task) => task.show) : [];
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>سلام، {profile.shop_name_fa}</h1>
      <Link href="/onboarding/score" className="card stack">
        {rating == null ? 'امتیاز و نظرها' : `امتیاز شما ★ ${rating.toLocaleString('fa-IR', { minimumFractionDigits: 1 })}`}
      </Link>
        <span className={`vp-pill ${profile.status}`}>{profile.status_fa}</span>
      </div>
      {profile.selling_blocked_reason && (
        <div className="vp-banner bad" role="alert"><b>فروش متوقف است:</b> مجوز الزامی شما منقضی شده و پیشنهادهایتان در فروشگاه نمایش داده نمی‌شود. <Link href="/onboarding?step=licenses">ثبت مجوز تمدیدشده</Link></div>
      )}
      <Msg kind="err" text={err} />
      {d && !d.core_reachable && <Msg kind="err" text="ارتباط با سرویس مرکزی برقرار نیست؛ برخی آمارها ناقص است." />}
      {d && <section className="card stack">
        <h2 style={{ margin: 0 }}>کارهای امروز</h2>
        {tasks.length ? tasks.map((task) => (
          <div className="row" key={task.href} style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <div className="stack"><strong>{task.label}</strong>{task.due && <small className="muted">مهلت {formatJalali(task.due)}</small>}</div>
            <Link className="btn secondary sm" href={task.href}>{task.action}</Link>
          </div>
        )) : <Empty title="کار فوری ندارید" />}
      </section>}
      {d && (
        <div className="vp-grid" style={{ fontSize: 'var(--text-sm)' }}>
          <Link href="/orders?status=new" className="card vp-stat"><b>{faNum(d.suborders.awaiting_accept)}</b>منتظر پذیرش</Link>
          <Link href="/orders?status=open" className="card vp-stat"><b>{faNum(d.suborders.open)}</b>سفارش باز</Link>
          <Link href="/offers" className="card vp-stat"><b>{faNum(d.offers.active)}</b>پیشنهاد فعال از {faNum(d.offers.total)}</Link>
          <Link href="/offers" className="card vp-stat"><b>{faNum(d.offers.out_of_stock)}</b>ناموجود</Link>
          <Link href="/requests" className="card vp-stat"><b>{faNum(d.product_requests_pending)}</b>درخواست کالا در انتظار</Link>
          <div className="card vp-stat"><b style={{ fontSize: '1.2rem' }}>{toman(d.delivered_revenue_toman)}</b>فروش تحویل‌شده</div>
        </div>
      )}
      <div className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.1rem' }}>شروع سریع</h2>
        <div className="row">
          <Link className="btn" href="/offers">افزودن پیشنهاد روی کالای موجود</Link>
          <Link className="btn secondary" href="/requests">درخواست کالای جدید</Link>
          <Link className="btn secondary" href="/orders">صندوق سفارش‌ها</Link>
        </div>
      </div>
    </div>
  );
}
