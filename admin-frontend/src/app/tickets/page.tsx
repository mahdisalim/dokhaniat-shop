'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Ticket = {
  id: number; subject: string; category_fa?: string; status: string;
  updated_at?: string | null; last_preview?: string; message_count?: number;
};
const STATUS_FA: Record<string, string> = { open: 'باز', answered: 'پاسخ‌داده‌شده', closed: 'بسته' };

export default function AdminTicketsPage() {
  const { ready } = useRequireAdmin();
  const [items, setItems] = useState<Ticket[]>([]);
  const [counts, setCounts] = useState<{ open: number; answered: number; closed: number } | null>(null);
  const [filter, setFilter] = useState('');
  const [q, setQ] = useState('');

  async function load() {
    const qs = new URLSearchParams();
    if (filter) qs.set('status', filter);
    if (q.trim()) qs.set('q', q.trim());
    const r = await api<{ items: Ticket[]; counts: { open: number; answered: number; closed: number } }>(`/orders/admin/tickets?${qs.toString()}`);
    setItems(r.items || []);
    setCounts(r.counts || null);
  }
  useEffect(() => { if (ready) { void load(); } }, [ready, filter]);

  if (!ready) return null;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>تیکت‌های پشتیبانی</h1>
        {counts && <div className="muted">باز {counts.open} — پاسخ‌داده‌شده {counts.answered} — بسته {counts.closed}</div>}
      </div>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {['', 'open', 'answered', 'closed'].map((s) => (
          <button key={s || 'all'} type="button" className={`chip ${filter === s ? 'active' : ''}`} onClick={() => setFilter(s)}>
            {s === '' ? 'همه' : STATUS_FA[s]}
          </button>
        ))}
        <form className="row" onSubmit={(e) => { e.preventDefault(); void load(); }}>
          <input className="input" aria-label="جستجوی تیکت‌ها" placeholder="جستجوی موضوع" value={q} onChange={(e) => setQ(e.target.value)} />
          <button type="submit" className="btn sm">جستجو</button>
        </form>
      </div>
      <div className="table-wrap">
      <ResponsiveTable className="table">
        <thead>
          <tr><th>شماره</th><th>موضوع</th><th>دسته</th><th>وضعیت</th><th>به‌روزرسانی</th><th scope="col">عملیات</th></tr>
        </thead>
        <tbody>
          {items.map((it) => (
            <tr key={it.id}>
              <td>#{it.id}</td>
              <td>{it.subject}<div className="muted" style={{ fontSize: 12 }}>{it.last_preview}</div></td>
              <td>{it.category_fa}</td>
              <td>{STATUS_FA[it.status] || it.status}</td>
              <td>{it.updated_at ? formatJalali(it.updated_at) : '—'}</td>
              <td><Link className="btn sm" href={`/tickets/${it.id}`}>مشاهده</Link></td>
            </tr>
          ))}
          {items.length === 0 && <tr><td colSpan={6} className="muted">تیکتی نیست</td></tr>}
        </tbody>
      </ResponsiveTable>
      </div>
    </div>
  );
}
