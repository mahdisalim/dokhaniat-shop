'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { formatJalali } from '@/lib/i18n';
import { ACCESS_LABEL, AccessStatus } from '@/components/account/WholesaleRequest';

type Notice = { id: number | string; status: AccessStatus | 'b2b_license_expiring'; days?: number; at: string; reason?: string };

export default function NotificationsPage() {
  const [prompts, setPrompts] = useState<{ id: number; order_id: number; vendor_name_fa: string }[]>([]);
  useEffect(() => { api<typeof prompts>('/orders/me/reviews/prompts').then(setPrompts).catch(() => {}); }, []);
  const [rows, setRows] = useState<Notice[] | null>(null);
  const [error, setError] = useState('');
  function load() {
    setError('');
    api<Notice[]>('/orders/b2b/me/notifications').then(setRows).catch((err: Error) => setError(err.message));
  }
  useEffect(() => { if (FEATURES.wholesale) load(); }, []);

  return <div className="stack">
    <h1>اعلان‌ها</h1>
    {prompts.map((prompt) => <Link className="card" key={prompt.id} href={`/account/orders/${prompt.order_id}`}>
      ثبت نظر دربارهٔ {prompt.vendor_name_fa}
    </Link>)}
    {error && <div role="alert">{error} <button className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {!FEATURES.wholesale && !prompts.length && <p>هنوز اعلانی ندارید.</p>}
    {FEATURES.wholesale && !rows && !error && <div className="card skeleton" style={{ height: 110 }} />}
    {rows?.length === 0 && !prompts.length && <p>هنوز اعلانی ندارید.</p>}
    {rows?.map((row) => <article key={row.id} className="card stack">
      {row.status === 'b2b_license_expiring'
        ? <Link href="/account/business">تمدید مجوز کسب‌وکار · {row.days?.toLocaleString('fa-IR')} روز تا انقضا</Link>
        : <Link href="/account/wholesale">{ACCESS_LABEL[row.status]}</Link>}
      {row.reason && <span>{row.reason}</span>}
      <span className="muted">{formatJalali(row.at)}</span>
    </article>)}
  </div>;
}
