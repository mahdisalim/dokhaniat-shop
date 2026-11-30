'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { formatJalali } from '@/lib/i18n';
import { ACCESS_LABEL, AccessItem, WholesaleConditions } from '@/components/account/WholesaleRequest';

type AccessResponse = { has_profile: boolean; blocked_by_admin: boolean; blocked_reason?: string; items: AccessItem[] };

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
  const [error, setError] = useState('');
  function load() {
    setError('');
    api<AccessResponse>('/orders/wholesale/access').then(setState).catch((err: Error) => setError(err.message));
  }
  useEffect(() => { if (FEATURES.wholesale) load(); }, []);
  if (!FEATURES.wholesale) return <p>فروش عمده فعال نیست</p>;

  return <section className="stack">
    <h1>خرید عمدهٔ من</h1>
    {error && <div role="alert"><p>{error}</p><button className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {!state && !error && <div className="card skeleton" style={{ height: 150 }} />}
    {state && <>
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
