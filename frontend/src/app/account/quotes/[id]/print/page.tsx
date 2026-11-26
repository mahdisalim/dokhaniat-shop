'use client';
import { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import type { Quote } from '@/lib/quotes';

export default function QuotePrintPage() {
  const { id } = useParams<{ id: string }>();
  const [q, setQ] = useState<Quote | null>(null);
  useEffect(() => { api<Quote>(`/orders/quotes/${id}`).then(setQ).catch(() => setQ(null)); }, [id]);
  if (!q) return <p className="muted">در حال بارگذاری…</p>;
  return (
    <div className="quote-print" dir="rtl">
      <div className="quote-print-actions row" style={{ marginBottom: 16 }}>
        <button type="button" className="btn" onClick={() => window.print()}>چاپ</button>
      </div>
      <h1 style={{ marginTop: 0 }}>پیش‌فاکتور {q.quote_number}</h1>
      <p>نسخه {q.version} · وضعیت: {q.status_fa}</p>
      {q.consultation ? <p>مشتری: {q.consultation.contact_name} — <span dir="ltr">{q.consultation.phone}</span></p> : null}
      {q.valid_until ? <p>اعتبار تا {formatJalali(q.valid_until)}</p> : null}
      <table style={{ width: '100%', borderCollapse: 'collapse' }}>
        <thead>
          <tr>
            {['شرح','تعداد','قیمت واحد','تخفیف','جمع'].map((h) => (
              <th key={h} style={{ borderBottom: '1px solid #ccc', textAlign: 'right', padding: 8 }}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {q.lines.map((ln) => (
            <tr key={ln.id}>
              <td style={{ padding: 8 }}>{ln.name_fa}{ln.kind === 'service' ? ' (خدمات)' : ''}</td>
              <td style={{ padding: 8 }}>{ln.qty}</td>
              <td style={{ padding: 8 }}>{formatToman(ln.unit_price_toman)}</td>
              <td style={{ padding: 8 }}>{ln.discount_toman ? formatToman(ln.discount_toman) : '—'}</td>
              <td style={{ padding: 8 }}>{formatToman(ln.line_total_toman)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>جمع جزء: {formatToman(q.subtotal_toman)}</p>
      {q.manual_discount_toman > 0 && <p>تخفیف توافقی: {formatToman(q.manual_discount_toman)}{q.manual_discount_reason ? ` — ${q.manual_discount_reason}` : ''}</p>}
      {q.discount_code_toman > 0 && <p>کد {q.discount_code}: {formatToman(q.discount_code_toman)}</p>}
      <p><strong>مبلغ نهایی: {formatToman(q.total_toman)} تومان</strong></p>
    </div>
  );
}
