'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useConfirm } from '@/context/ConfirmContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Alert = {
  id: number; product_id: number; product_name_fa: string; sku: string; channel: string; contact: string;
  user_id?: number | null; created_at?: string | null; notified_at?: string | null; available: number;
};
type Data = { items: Alert[]; pending_by_product: { product_id: number; name_fa: string; count: number }[] };

export default function StockAlertsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const confirm = useConfirm();
  const [status, setStatus] = useState<'pending' | 'notified' | 'all'>('pending');
  const [data, setData] = useState<Data>({ items: [], pending_by_product: [] });

  async function load() {
    setData(await api<Data>(`/catalog/admin/stock-alerts?status=${status}`));
  }
  useEffect(() => { if (ready) load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready, status]); // eslint-disable-line

  async function remove(a: Alert) {
    if (!(await confirm({ title: 'حذف درخواست «خبرم کن»', message: `درخواست ${a.contact} برای «${a.product_name_fa}» حذف می‌شود.`, danger: true, confirmLabel: 'حذف' }))) return;
    try { await api(`/catalog/admin/stock-alerts/${a.id}`, { method: 'DELETE' }); toast.push('حذف شد', 'ok'); await load(); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>درخواست‌های «موجود شد خبرم کن»</h1>
      <p className="muted" style={{ margin: 0 }}>
        وقتی موجودی کالا از صفر بیشتر شود، به این افراد خبر داده می‌شود. تا وصل شدن پیامک و ایمیل واقعی، اعلان فقط در لاگ سرور ثبت می‌شود.
      </p>
      {!!data.pending_by_product.length && (
        <div className="card stack">
          <strong>بیشترین درخواست‌های در انتظار</strong>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            {data.pending_by_product.map((p) => (
              <Link key={p.product_id} className="chip" href={`/products/${p.product_id}`}>{p.name_fa} <span className="muted">({p.count.toLocaleString('fa-IR')})</span></Link>
            ))}
          </div>
        </div>
      )}
      <div className="row" style={{ gap: 6 }}>
        {([['pending', 'در انتظار'], ['notified', 'اطلاع‌داده‌شده'], ['all', 'همه']] as const).map(([k, l]) => (
          <button key={k} type="button" className={`chip ${status === k ? 'active' : ''}`} onClick={() => setStatus(k)}>{l}</button>
        ))}
      </div>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>کالا</th><th>تماس</th><th>موجودی فعلی</th><th>ثبت</th><th>اطلاع‌رسانی</th><th scope="col">عملیات</th></tr></thead>
          <tbody>
            {data.items.map((a) => (
              <tr key={a.id}>
                <td><Link href={`/products/${a.product_id}`}>{a.product_name_fa}</Link> <span className="muted" dir="ltr">{a.sku}</span></td>
                <td dir="ltr" style={{ textAlign: 'right' }}>{a.contact} <span className="muted">({a.channel === 'sms' ? 'پیامک' : 'ایمیل'})</span></td>
                <td>{a.available.toLocaleString('fa-IR')}</td>
                <td>{a.created_at ? formatJalali(a.created_at) : '—'}</td>
                <td>{a.notified_at ? formatJalali(a.notified_at) : <span className="badge">در انتظار</span>}</td>
                <td><button type="button" className="btn sm ghost" onClick={() => remove(a)}>حذف</button></td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
        {!data.items.length && <p className="muted">موردی نیست</p>}
      </div>
    </div>
  );
}
