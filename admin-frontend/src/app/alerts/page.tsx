'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Item = { id: number; sku: string; name_fa: string; stock: number; low_stock_threshold: number; is_active: boolean };

export default function AlertsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [items, setItems] = useState<Item[]>([]);
  useEffect(() => {
    if (!ready) return;
    api<{ items: Item[] }>('/catalog/admin/alerts/low-stock').then((r) => setItems(r.items || [])).catch((e) => toast.push(String(e.message || e), 'danger'));
  }, [ready]); // eslint-disable-line
  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>هشدار کم‌موجودی</h1>
      <p className="muted">پیش‌فرض آستانه سراسری ۵ (قابل تنظیم per-product).</p>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>SKU</th><th>نام</th><th>موجودی</th><th>آستانه</th><th scope="col">عملیات</th></tr></thead>
          <tbody>
            {items.map((p) => (
              <tr key={p.id}>
                <td>{p.sku}</td>
                <td>{p.name_fa}</td>
                <td style={{ color: p.stock <= 0 ? 'var(--color-danger)' : undefined }}>{p.stock}</td>
                <td>{p.low_stock_threshold}</td>
                <td><Link className="btn sm" href={`/products/${p.id}`}>ویرایش</Link></td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
      </div>
      {!items.length && <p className="muted">موردی نیست</p>}
    </div>
  );
}
