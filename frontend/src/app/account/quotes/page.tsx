'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import type { Quote } from '@/lib/quotes';
import { formatRemain } from '@/lib/quotes';

export default function QuotesPage() {
  const [data, setData] = useState<{ items: Quote[]; badge: number } | null>(null);
  useEffect(() => {
    api<{ items: Quote[]; badge: number }>('/orders/quotes/mine').then(setData).catch(() => setData({ items: [], badge: 0 }));
  }, []);
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>پیش‌فاکتورها {data && data.badge > 0 ? <span className="badge trust">{data.badge}</span> : null}</h1>
      {!data && <div className="card skeleton" style={{ height: 140 }} />}
      {data && !data.items.length && <p className="muted">پیش‌فاکتوری برای شما ثبت نشده است.</p>}
      {data?.items.map((q) => (
        <article key={q.id} className="card stack">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <strong>{q.quote_number} · نسخه {q.version}</strong>
            <span className={`badge ${q.status === 'accepted' ? 'ok' : q.status === 'expired' ? 'muted' : 'trust'}`}>{q.status_fa}</span>
          </div>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span className="price">{formatToman(q.total_toman)}</span>
            {q.sent_at ? <span className="muted">{formatJalali(q.sent_at)}</span> : null}
          </div>
          {q.status === 'sent' && q.seconds_remaining != null ? (
            <div className="quote-countdown">اعتبار باقی‌مانده: {formatRemain(q.seconds_remaining)}</div>
          ) : null}
          <Link className="btn sm" href={`/account/quotes/${q.id}`}>مشاهده</Link>
        </article>
      ))}
    </div>
  );
}
