'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

type ClubData = { enabled: boolean; balance: number; pending_points: number; expiring_points_30d: number; tier: { id: number; name_fa: string; min_spend_toman: number; earn_multiplier_percent: number } | null; recent_ledger: { id: number; kind: string; channel: string; points: number; note: string; created_at: string | null }[] };
type Subscription = { active: boolean; subscription: { id: number; title_fa: string; level_code: string; starts_at: string; ends_at: string; duration_months: number; perks: { type: string; params: Record<string, unknown> }[] } | null };
const kindNames: Record<string, string> = { earn: 'امتیاز خرید', earn_pending: 'امتیاز در انتظار', spend: 'خرج امتیاز', expire: 'انقضای امتیاز', adjust: 'اصلاح امتیاز', reverse: 'برگشت امتیاز', cashback: 'بازگشت امتیاز' };

export default function AccountClubPage() {
  const toast = useToast();
  const [club, setClub] = useState<ClubData | null>(null);
  const [subscription, setSubscription] = useState<Subscription | null>(null);
  const [tab, setTab] = useState<'overview' | 'missions' | 'history'>('overview');
  const [error, setError] = useState('');
  useEffect(() => {
    let cancelled = false;
    Promise.all([api<ClubData>('/club/me'), api<Subscription>('/club/subscriptions/me')]).then(([c, s]) => {
      if (!cancelled) { setClub(c); setSubscription(s); }
    }).catch((e) => { if (!cancelled) setError(String(e.message || e)); });
    const params = new URLSearchParams(window.location.search);
    if (params.has('paid')) toast.push('پرداخت ثبت شد؛ وضعیت اشتراک را همین‌جا بررسی کنید.', 'ok');
    if (params.has('pending')) toast.push('پرداخت انجام شده و فعال‌سازی اشتراک در حال پیگیری است.', 'danger');
    if (params.has('failed')) toast.push('پرداخت اشتراک تکمیل نشد.', 'danger');
    if (params.has('refund')) toast.push('پرداخت نیازمند بررسی و بازپرداخت است.', 'danger');
    if (params.toString()) window.history.replaceState(null, '', '/account/club');
    return () => { cancelled = true; };
  }, []); // eslint-disable-line

  if (!club || !subscription) return <div className="stack"><h1>باشگاه من</h1>{error ? <section className="card" role="alert"><p>{error}</p><button className="btn secondary" onClick={() => window.location.reload()}>تلاش دوباره</button></section> : <div className="card skeleton" style={{ height: 220 }} />}</div>;
  if (!club.enabled) return <div className="stack"><h1>باشگاه من</h1><section className="card stack"><p>باشگاه در حال حاضر فعال نیست.</p></section></div>;
  return <div className="stack fade-up">
    <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><h1 style={{ margin: 0 }}>باشگاه من</h1><Link className="btn secondary" href="/club/plans">مشاهدهٔ اشتراک‌ها</Link></div>
    <section className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 190px), 1fr))', gap: 12 }}>
      <article className="card stack"><span className="muted">امتیاز قابل استفاده</span><strong style={{ fontSize: '2rem' }}>{club.balance.toLocaleString('fa-IR')}</strong></article>
      <article className="card stack"><span className="muted">امتیاز در انتظار</span><strong style={{ fontSize: '2rem' }}>{club.pending_points.toLocaleString('fa-IR')}</strong></article>
      <article className="card stack"><span className="muted">انقضا در ۳۰ روز آینده</span><strong style={{ fontSize: '2rem' }}>{club.expiring_points_30d.toLocaleString('fa-IR')}</strong></article>
    </section>
    <section className="card stack"><div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><div><h2 style={{ margin: 0 }}>سطح عضویت</h2><p>{club.tier?.name_fa || 'عضو باشگاه'}{club.tier ? ` · ضریب امتیاز ${club.tier.earn_multiplier_percent}٪` : ''}</p></div><div className="row"><span className={`badge ${subscription.active ? 'success' : ''}`}>{subscription.active ? 'اشتراک فعال' : 'بدون اشتراک فعال'}</span><Link className="btn sm" href="/club/plans">{subscription.active ? 'تمدید یا ارتقا' : 'انتخاب اشتراک'}</Link></div></div>
      {subscription.subscription && <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><strong>{subscription.subscription.title_fa}</strong><span>تا {formatJalali(subscription.subscription.ends_at)}</span></div>}
    </section>
    <nav className="row" role="tablist" aria-label="بخش‌های باشگاه" style={{ flexWrap: 'wrap' }}>
      <button role="tab" aria-selected={tab === 'overview'} className={`btn ${tab === 'overview' ? '' : 'secondary'}`} onClick={() => setTab('overview')}>نمای کلی</button>
      <button role="tab" aria-selected={tab === 'missions'} className={`btn ${tab === 'missions' ? '' : 'secondary'}`} onClick={() => setTab('missions')}>مأموریت‌ها</button>
      <button role="tab" aria-selected={tab === 'history'} className={`btn ${tab === 'history' ? '' : 'secondary'}`} onClick={() => setTab('history')}>تاریخچه</button>
    </nav>
    {tab === 'overview' && <section className="card stack"><h2>مزایای اشتراک</h2>{subscription.subscription ? <ul>{subscription.subscription.perks.map((perk, i) => <li key={`${perk.type}-${i}`}>{perk.type}{perk.params?.count ? `: ${String(perk.params.count)}` : ''}</li>)}</ul> : <p className="muted">با انتخاب اشتراک، مزایای ویژه برای شما فعال می‌شود.</p>}</section>}
    {tab === 'missions' && <section className="card stack"><h2>مأموریت‌های من</h2><p className="muted">مأموریت‌ها و چالش‌ها به‌زودی در این بخش نمایش داده می‌شوند.</p></section>}
    {tab === 'history' && <section className="card stack"><h2>تاریخچه امتیاز</h2>{club.recent_ledger.length ? club.recent_ledger.map((row) => <div key={row.id} className="row" style={{ justifyContent: 'space-between', borderBottom: '1px solid var(--border, #ddd)', paddingBlock: 8, flexWrap: 'wrap' }}><span>{kindNames[row.kind] || row.note || row.kind} · {row.channel === 'wholesale' ? 'عمده' : 'خرده'}</span><strong dir="ltr" style={{ color: row.points > 0 ? 'var(--success, #247a43)' : undefined }}>{row.points > 0 ? '+' : ''}{row.points.toLocaleString('fa-IR')}</strong><time className="muted">{row.created_at ? formatJalali(row.created_at) : '—'}</time></div>) : <p className="muted">تراکنشی ثبت نشده است.</p>}</section>}
    {club.tier && <p className="muted">حداقل خرید لازم برای سطح فعلی: {formatToman(club.tier.min_spend_toman)} تومان</p>}
  </div>;
}
