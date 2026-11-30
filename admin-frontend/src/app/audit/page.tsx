'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { useUserNames } from '@/hooks/useUserNames';

type Row = { id: number; actor_user_id?: number | null; actor_email?: string; action: string; entity_type: string; entity_id: string; created_at?: string };

const PAGE = 50;

export default function AuditPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [items, setItems] = useState<Row[]>([]);
  const [src, setSrc] = useState<'catalog' | 'orders'>('catalog');
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const names = useUserNames(items.map((r) => r.actor_user_id || 0));

  useEffect(() => { setPage(1); }, [src]);
  useEffect(() => {
    if (!ready) return;
    const path = src === 'catalog' ? '/catalog/admin/audit' : '/orders/admin/audit';
    api<{ items: Row[]; total?: number }>(`${path}?page=${page}&page_size=${PAGE}`)
      .then((r) => { setItems(r.items || []); setTotal(Number(r.total || 0)); })
      .catch((e) => toast.push(String(e.message || e), 'danger'));
  }, [ready, src, page]); // eslint-disable-line

  // #36: show the real person (name + email from the user id), not just "admin".
  function who(r: Row) {
    const u = r.actor_user_id ? names[r.actor_user_id] : undefined;
    const email = u?.email || (r.actor_email && r.actor_email.includes('@') ? r.actor_email : '');
    const name = u?.full_name || '';
    if (!name && !email) return r.actor_email || (r.actor_user_id ? `کاربر ${r.actor_user_id}` : '—');
    return (
      <span>
        {name || email}
        {name && email ? <span className="muted" dir="ltr" style={{ display: 'block', fontSize: 12 }}>{email}</span> : null}
      </span>
    );
  }

  const pages = Math.max(1, Math.ceil(total / PAGE));
  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>لاگ تغییرات</h1>
      <div className="row" style={{ gap: 6 }}>
        <button type="button" className={`chip ${src === 'catalog' ? 'active' : ''}`} onClick={() => setSrc('catalog')}>کاتالوگ</button>
        <button type="button" className={`chip ${src === 'orders' ? 'active' : ''}`} onClick={() => setSrc('orders')}>سفارش</button>
      </div>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>#</th><th>چه کسی</th><th>عمل</th><th>موجودیت</th><th>زمان</th></tr></thead>
          <tbody>
            {items.map((r) => (
              <tr key={`${src}-${r.id}`}>
                <td>{r.id}</td>
                <td>{who(r)}</td>
                <td>{r.action}</td>
                <td>{r.entity_type}:{r.entity_id}</td>
                <td>{r.created_at ? formatJalali(r.created_at) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
      </div>
      {!items.length && <p className="muted">رکوردی نیست</p>}
      {pages > 1 && (
        <div className="row" style={{ justifyContent: 'center', gap: 8, alignItems: 'center' }}>
          <button type="button" className="btn sm secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>جدیدتر</button>
          <span className="muted">صفحه {page.toLocaleString('fa-IR')} از {pages.toLocaleString('fa-IR')}</span>
          <button type="button" className="btn sm secondary" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>قدیمی‌تر</button>
        </div>
      )}
    </div>
  );
}
