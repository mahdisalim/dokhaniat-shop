'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { ORDER_STATUS_FA, CONSULT_STATUS_FA, statusFa } from '@/lib/status';
import { formatPersianNumber, toPersianDigits } from '@/lib/digits';

type Overview = { products_total?: number; products_active?: number; low_stock?: number };
type Stats = {
  orders_total?: number; orders_paid?: number; revenue_toman?: number; revenue_pipeline_toman?: number;
  status_counts?: Record<string, number>; revenue_by_day?: { day: string; total: number }[];
  consultations_total?: number; consultations_by_status?: Record<string, number>; days?: number;
};
type Best = { product_id: number; name_fa: string; qty_sold: number; revenue_toman: number };

export default function ReportsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [best, setBest] = useState<Best[]>([]);
  const [lowConv, setLowConv] = useState<any[]>([]);
  const [days, setDays] = useState(30);
  const [channel, setChannel] = useState('');
  const args = new URLSearchParams({ days: String(days), ...(channel ? { channel } : {}) });

  useEffect(() => {
    if (!ready) return;
    Promise.all([
      api<Overview>('/catalog/admin/reports/overview'),
      api<Stats>(`/orders/admin/stats?${args}`),
      api<{ items: Best[] }>(`/orders/admin/reports/best-sellers?${args}`),
      api<{ items: any[] }>('/catalog/admin/reports/high-view-low-conversion'),
    ]).then(([o, s, b, l]) => {
      setOverview(o); setStats(s); setBest(b.items || []); setLowConv(l.items || []);
    }).catch((e) => toast.push(String(e.message || e), 'danger'));
  }, [ready, days, channel]); // eslint-disable-line

  if (!ready) return <p className="muted">…</p>;
  const statusCounts = stats?.status_counts || {};
  const consultCounts = stats?.consultations_by_status || {};

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>گزارش‌ها</h1>
        <select className="input" style={{ width: 'auto' }} value={channel} aria-label="کانال فروش"
          onChange={(event) => setChannel(event.target.value)}>
          <option value="">همهٔ کانال‌ها</option><option value="retail">خرده</option><option value="wholesale">عمده</option>
        </select>
        <select className="input" style={{ width: 'auto' }} value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="بازه گزارش">
          <option value={7}>۷ روز</option>
          <option value={14}>۱۴ روز</option>
          <option value={30}>۳۰ روز</option>
          <option value={90}>۹۰ روز</option>
        </select>
      </div>
      <div className="grid grid-3">
        <div className="card stack"><div className="muted">محصولات فعال</div><strong>{overview?.products_active == null ? '—' : formatPersianNumber(overview.products_active)} / {overview?.products_total == null ? '—' : formatPersianNumber(overview.products_total)}</strong></div>
        <div className="card stack"><div className="muted">کم‌موجودی</div><strong>{overview?.low_stock == null ? '—' : formatPersianNumber(overview.low_stock)}</strong></div>
        <div className="card stack"><div className="muted">سفارش‌ها</div><strong>{stats?.orders_total == null ? '—' : formatPersianNumber(stats.orders_total)}</strong></div>
        <div className="card stack"><div className="muted">پرداخت قطعی</div><strong>{formatToman(stats?.revenue_toman || 0)}</strong></div>
        <div className="card stack"><div className="muted">درآمد مسیر تحویل</div><strong>{formatToman(stats?.revenue_pipeline_toman || 0)}</strong></div>
        <div className="card stack"><div className="muted">مشاوره‌ها</div><strong>{stats?.consultations_total ?? '—'}</strong></div>
      </div>
      <div className="card stack">
        <strong>وضعیت سفارش‌ها</strong>
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          {Object.keys(statusCounts).length === 0 && <p className="muted">هنوز سفارشی نیست</p>}
          {Object.entries(statusCounts).map(([k, v]) => (
            <span key={k} className="badge">{statusFa(ORDER_STATUS_FA, k)}: {formatPersianNumber(v)}</span>
          ))}
        </div>
      </div>
      <div className="card stack">
        <strong>وضعیت مشاوره‌ها</strong>
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          {Object.keys(consultCounts).length === 0 && <p className="muted">مشاوره‌ای ثبت نشده</p>}
          {Object.entries(consultCounts).map(([k, v]) => (
            <span key={k} className="badge">{statusFa(CONSULT_STATUS_FA, k)}: {formatPersianNumber(v)}</span>
          ))}
        </div>
      </div>
      <div className="card stack">
        <strong>درآمد روزانه ({formatPersianNumber(days)} روز)</strong>
        <div className="table-wrap"><ResponsiveTable className="table"><thead><tr><th>روز</th><th>مبلغ</th></tr></thead>
          <tbody>{(stats?.revenue_by_day || []).map((r) => <tr key={r.day}><td dir="ltr">{toPersianDigits(r.day)}</td><td>{formatToman(r.total)}</td></tr>)}</tbody>
        </ResponsiveTable></div>
      </div>
      <div className="card stack">
        <strong>پرفروش‌ها ({formatPersianNumber(days)} روز)</strong>
        <div className="table-wrap"><ResponsiveTable className="table"><thead><tr><th>محصول</th><th>تعداد</th><th>درآمد</th></tr></thead>
          <tbody>{best.map((r) => <tr key={r.product_id}><td>{r.name_fa}</td><td>{formatPersianNumber(r.qty_sold)}</td><td>{formatToman(r.revenue_toman)}</td></tr>)}</tbody>
        </ResponsiveTable></div>
        {!best.length && <p className="muted">هنوز فروش کافی نیست</p>}
      </div>
      <div className="card stack">
        <strong>بازدید بالا / تبدیل پایین</strong>
        <div className="table-wrap"><ResponsiveTable className="table"><thead><tr><th>محصول</th><th>بازدید</th><th>موجودی</th></tr></thead>
          <tbody>{lowConv.map((r) => <tr key={r.id}><td>{r.name_fa}</td><td>{formatPersianNumber(r.view_count)}</td><td>{formatPersianNumber(r.stock)}</td></tr>)}</tbody>
        </ResponsiveTable></div>
      </div>
    </div>
  );
}
