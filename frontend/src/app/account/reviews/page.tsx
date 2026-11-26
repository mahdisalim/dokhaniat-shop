'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { REVIEW_STATUS_FA, statusLabel } from '@/lib/account';

type Row = {
  id: number; product_id: number; product_name_fa?: string; rating: number;
  body_fa: string; status: string; created_at: string;
};

export default function ReviewsPage() {
  const [rows, setRows] = useState<Row[] | null>(null);
  useEffect(() => {
    api<Row[]>('/catalog/reviews/mine').then(setRows).catch(() => setRows([]));
  }, []);

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>نظرهای من</h1>
      {!rows && <div className="card skeleton" style={{ height: 140 }} />}
      {rows && !rows.length && <p className="muted">هنوز نظری ثبت نکرده‌اید. پس از خرید می‌توانید در صفحه محصول نظر بگذارید.</p>}
      {rows?.map((r) => (
        <article key={r.id} className="card stack">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <Link href={`/product/${r.product_id}`}><strong>{r.product_name_fa || `محصول #${r.product_id}`}</strong></Link>
            <span className={`badge ${r.status === 'approved' ? 'ok' : r.status === 'rejected' ? 'muted' : 'accent'}`}>
              {statusLabel(REVIEW_STATUS_FA, r.status)}
            </span>
          </div>
          <div>{'★'.repeat(r.rating)}{'☆'.repeat(Math.max(0, 5 - r.rating))}</div>
          {r.body_fa ? <div>{r.body_fa}</div> : null}
          <div className="muted">{formatJalali(r.created_at)}</div>
        </article>
      ))}
    </div>
  );
}
