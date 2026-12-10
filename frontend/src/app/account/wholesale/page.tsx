'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { formatJalali } from '@/lib/i18n';
import { ACCESS_LABEL, AccessItem, WholesaleConditions } from '@/components/account/WholesaleRequest';

type AccessResponse = { has_profile: boolean; license_expires_at?: string | null; blocked_by_admin: boolean; blocked_reason?: string; items: AccessItem[] };
type WholesaleClub = { enabled: boolean; tiers_enabled: boolean; window_days: number; balance: number; pending_points: number; spend_window_toman: number;
  tier: { name_fa: string; discount_percent: number; discount_cap_toman?: number | null } | null;
  next_tier: { name_fa: string; remaining_toman: number } | null;
  recent_ledger: { id: number; kind: string; points: number; note: string; created_at?: string | null }[] };

function AccessRow({ item, blocked, refresh }: { item: AccessItem; blocked: boolean; refresh: () => void }) {
  const [seller, setSeller] = useState<WholesaleConditions | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    api<WholesaleConditions>(`/orders/wholesale/vendors/${item.vendor_id}/conditions`, { auth: false })
      .then(setSeller).catch(() => {});
  }, [item.vendor_id]);

  async function withdraw() {
    setError('');
    try {
      await api(`/orders/wholesale/access/${item.id}/withdraw`, { method: 'POST' });
      refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const disabled = blocked || seller?.suspended;
  return <article className="card stack">
    <h2>{seller?.store_name || `فروشنده ${item.vendor_id.toLocaleString('fa-IR')}`}</h2>
    <p>{disabled ? ACCESS_LABEL.suspended : ACCESS_LABEL[item.status]}</p>
    <p className="muted">{formatJalali(item.requested_at)} {item.reason}</p>
    {error && <p role="alert">{error}</p>}
    {!disabled && item.status === 'requested' && <button className="btn secondary" type="button" onClick={() => void withdraw()}>لغو</button>}
    {!disabled && ['rejected', 'withdrawn'].includes(item.status) && <Link className="btn secondary"
      href={`/account/business?vendor=${item.vendor_id}`}>درخواست دوباره</Link>}
  </article>;
}

export default function MyWholesale() {
  const [state, setState] = useState<AccessResponse | null>(null);
  const [club, setClub] = useState<WholesaleClub | null>(null);
  const [clubError, setClubError] = useState('');
  const [error, setError] = useState('');
  function load() {
    setError('');
    api<AccessResponse>('/orders/wholesale/access').then(setState).catch((err: Error) => setError(err.message));
  }
  useEffect(() => { if (FEATURES.wholesale) {
    load();
    api<WholesaleClub>('/club/me/wholesale').then(setClub).catch((err: Error) => setClubError(err.message));
  } }, []);
  if (!FEATURES.wholesale) return <p>فروش عمده فعال نیست</p>;

  const daysLeft = state?.license_expires_at
    ? Math.ceil((Date.parse(state.license_expires_at + 'T23:59:59+03:30') - Date.now()) / 86400000) : null;

  return <section className="stack">
    <h1>خرید عمدهٔ من</h1>
    {clubError && <p className="muted" role="status">اطلاعات باشگاه عمده در دسترس نیست.</p>}
    {club && <section className="card stack" aria-labelledby="wholesale-club-title">
      <h2 id="wholesale-club-title">سطح و امتیاز عمده</h2>
      <p>سطح فعلی: {club.tier?.name_fa || 'پایه'} · تخفیف سطح: {club.tier?.discount_percent || 0}٪
        {club.tier?.discount_cap_toman ? ` تا ${club.tier.discount_cap_toman.toLocaleString('fa-IR')} تومان` : ''}</p>
      {club.tiers_enabled && club.window_days > 0 && <p>خرید عمده در {club.window_days.toLocaleString('fa-IR')} روز اخیر: {club.spend_window_toman.toLocaleString('fa-IR')} تومان</p>}
      {club.next_tier && <p>تا سطح {club.next_tier.name_fa}: {club.next_tier.remaining_toman.toLocaleString('fa-IR')} تومان خرید دیگر</p>}
      {club.enabled && <>
        <p>امتیاز قابل استفاده: {club.balance.toLocaleString('fa-IR')} · در انتظار: {club.pending_points.toLocaleString('fa-IR')}</p>
        <Link href="/account/club?tab=rewards" className="btn secondary">خرج امتیاز در جوایز باشگاه</Link>
        <div className="stack"><h3>تاریخچهٔ امتیاز عمده</h3>
          {club.recent_ledger.length ? club.recent_ledger.map((row) => <p key={row.id}>
            {row.points > 0 ? '+' : ''}{row.points.toLocaleString('fa-IR')} · {row.note || row.kind}
          </p>) : <p className="muted">هنوز امتیاز عمده‌ای ثبت نشده است.</p>}
        </div>
      </>}
    </section>}
    {error && <div role="alert"><p>{error}</p><button className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {!state && !error && <div className="card skeleton" style={{ height: 150 }} />}
    {state && <>
      {daysLeft !== null && daysLeft <= 30 && <p className="card" role="status">
        {daysLeft <= 0 ? 'اعتبار مجوز کسب‌وکار شما به پایان رسیده است.' : 'اعتبار مجوز کسب‌وکار شما رو به پایان است.'}
        {' '}تاریخ انقضا {formatJalali(state.license_expires_at!)}
      </p>}
      {state.blocked_by_admin && <div className="card" role="status">
        <p>خرید عمده برای این حساب مسدود است. {state.blocked_reason}</p>
        <Link href="/account/support">پشتیبانی</Link>
      </div>}
      <Link href="/account/business" className="btn">{state.has_profile ? 'ویرایش پروفایل کسب‌وکار' : 'تکمیل پروفایل کسب‌وکار'}</Link>
      {!state.items.length && <p>هنوز از فروشنده‌ای درخواست نداده‌اید. روی صفحهٔ هر کالا، کنار فروشنده، «درخواست خرید عمده» را بزنید.</p>}
      {state.items.map((item) => <AccessRow key={item.id} item={item} blocked={state.blocked_by_admin} refresh={load} />)}
    </>}
  </section>;
}
