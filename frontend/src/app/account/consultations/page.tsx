'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { CONSULT_STATUS_FA, statusLabel } from '@/lib/account';

type Row = {
  id: number; project_type_fa?: string; status: string; created_at?: string | null;
  note_fa?: string; preferred_visit_jalali?: string | null; converted_order_id?: number | null;
  details_fa?: { label_fa: string; value_fa: string }[];
  quotes?: { id: number; quote_number: string; version: number; status: string; status_fa: string }[];
};

export default function ConsultationsPage() {
  const [rows, setRows] = useState<Row[] | null>(null);
  useEffect(() => {
    api<Row[]>('/orders/consultations/mine').then(setRows).catch(() => setRows([]));
  }, []);

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>مشاوره‌ها</h1>
        <Link className="btn sm secondary" href="/consult">درخواست مشاوره جدید</Link>
      </div>
      {!rows && <div className="card skeleton" style={{ height: 140 }} />}
      {rows && !rows.length && <p className="muted">هنوز درخواست مشاوره‌ای ثبت نکرده‌اید.</p>}
      {rows?.map((r) => (
        <article key={r.id} className="card stack">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{r.project_type_fa || 'مشاوره'}</strong>
            <span className={`badge ${r.status === 'done' ? 'ok' : r.status === 'cancelled' ? 'muted' : 'trust'}`}>
              {statusLabel(CONSULT_STATUS_FA, r.status)}
            </span>
          </div>
          {r.created_at ? <div className="muted">{formatJalali(r.created_at)}</div> : null}
          {r.preferred_visit_jalali ? <div>زمان پیشنهادی: {r.preferred_visit_jalali}</div> : null}
          {r.note_fa ? <div>{r.note_fa}</div> : null}
          {!!r.details_fa?.length && (
            <ul style={{ margin: 0 }}>
              {r.details_fa.map((d, i) => <li key={i}>{d.label_fa}: {d.value_fa}</li>)}
            </ul>
          )}
          {!!r.quotes?.length && (
            <div className="stack">
              {r.quotes.map((q) => (
                <Link key={q.id} href={`/account/quotes/${q.id}`}>پیش‌فاکتور {q.quote_number} (نسخه {q.version}) — {q.status_fa}</Link>
              ))}
            </div>
          )}
          {r.converted_order_id ? <Link href={`/account/orders/${r.converted_order_id}`}>سفارش مرتبط #{r.converted_order_id}</Link> : null}
        </article>
      ))}
    </div>
  );
}
