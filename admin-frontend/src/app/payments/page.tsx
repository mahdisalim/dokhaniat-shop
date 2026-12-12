'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Payment = {
  id: number; order_id: number; amount_toman: number; gateway_code: string;
  status: string; authority?: string | null; ref_id?: string | null; created_at?: string | null; note?: string;
};

const STATUS_FA: Record<string, string> = {
  initiated: 'شروع‌شده', pending: 'در انتظار', paid: 'پرداخت‌شده', failed: 'ناموفق',
  refunded: 'مستردشده', cancelled: 'لغوشده', verified: 'تأییدشده', redirected: 'منتظر بازگشت از درگاه',
  amount_mismatch: 'مغایرت مبلغ', paid_needs_refund: 'نیازمند بازپرداخت', paid_order_sync_failed: 'پرداخت‌شده، ثبت سفارش ناقص',
};
const WARN = new Set(['amount_mismatch', 'paid_needs_refund', 'paid_order_sync_failed']);

export default function PaymentsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [rows, setRows] = useState<Payment[]>([]);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');

  async function refresh() {
    const qp = new URLSearchParams();
    if (q.trim()) qp.set('q', q.trim());
    if (status) qp.set('status', status);
    const list = await api<Payment[]>(`/payments/admin/payments${qp.toString() ? `?${qp}` : ''}`);
    setRows(Array.isArray(list) ? list : []);
  }

  useEffect(() => {
    if (!ready) return;
    const t = setTimeout(() => { refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, 250);
    return () => clearTimeout(t);
  }, [ready, q, status]); // eslint-disable-line

  if (!ready) return <p className="muted">…</p>;
  const statuses = Array.from(new Set(rows.map((r) => r.status).filter(Boolean)));

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>پرداخت‌ها</h1>
        <a className="muted" href="/payments/reconciliation">تطبیق روزانه ←</a>
      </div>
      <div className="card row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <input className="input" style={{ width: 220 }} aria-label="جستجوی پرداخت‌ها" placeholder="جستجوی سفارش، مرجع، درگاه…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="input" style={{ width: 'auto' }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="وضعیت پرداخت">
          <option value="">همه وضعیت‌ها</option>
          {['initiated', 'redirected', 'pending', 'paid', 'paid_needs_refund', 'amount_mismatch', 'verified', 'failed', 'refunded', 'cancelled', ...statuses].filter((v, i, a) => a.indexOf(v) === i).map((s) => (
            <option key={s} value={s}>{STATUS_FA[s] || s}</option>
          ))}
        </select>
      </div>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>شناسه</th><th>سفارش</th><th>مبلغ</th><th>درگاه</th><th>وضعیت</th><th>مرجع</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td>
                <td><a href={`/orders/${r.order_id}`}>#{r.order_id}</a></td>
                <td>{formatToman(r.amount_toman)}</td>
                <td>{r.gateway_code}</td>
                <td>{WARN.has(r.status) ? <span className="badge danger" title={r.note || undefined}>{STATUS_FA[r.status]}</span> : (STATUS_FA[r.status] || r.status)}</td>
                <td dir="ltr">{r.ref_id || r.authority || '—'}</td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
      </div>
      {!rows.length && <p className="muted">پرداختی ثبت نشده است.</p>}
    </div>
  );
}
