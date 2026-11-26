'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import type { Quote } from '@/lib/quotes';
import { formatRemain } from '@/lib/quotes';

export default function QuoteDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const [q, setQ] = useState<Quote | null>(null);
  const [code, setCode] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  function refresh() {
    return api<Quote>(`/orders/quotes/${id}`).then(setQ);
  }
  useEffect(() => { refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, [id]); // eslint-disable-line

  async function act(path: string, body?: unknown) {
    setBusy(true);
    try {
      const res = await api<Quote>(`/orders/quotes/${id}${path}`, {
        method: 'POST', body: body ? JSON.stringify(body) : undefined,
      });
      setQ(res);
      toast.push('ثبت شد', 'ok');
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally { setBusy(false); }
  }

  if (!q) return <div className="card skeleton" style={{ height: 220 }} />;

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <h1 style={{ margin: 0 }}>{q.quote_number} <span className="muted">نسخه {q.version}</span></h1>
        <span className="badge trust">{q.status_fa}</span>
      </div>
      {q.status === 'sent' && q.seconds_remaining != null && (
        <div className="quote-countdown">اعتبار باقی‌مانده: {formatRemain(q.seconds_remaining)}</div>
      )}
      {q.valid_until && <div className="muted">اعتبار تا {formatJalali(q.valid_until)}</div>}
      {q.stock_warning && (
        <div className="card" role="status" style={{ color: 'var(--color-danger)' }}>
          موجودی فعلی برخی اقلام کمتر از تعداد این پیش‌فاکتور است.
        </div>
      )}
      <div className="card table-wrap">
        <table>
          <thead><tr><th>شرح</th><th>تعداد</th><th>قیمت واحد</th><th>تخفیف</th><th>جمع</th></tr></thead>
          <tbody>
            {q.lines.map((ln) => (
              <tr key={ln.id}>
                <td>{ln.name_fa}{ln.kind === 'service' ? ' (خدمات)' : ''}{ln.note ? <div className="muted">{ln.note}</div> : null}</td>
                <td>{ln.qty}</td>
                <td>{formatToman(ln.unit_price_toman)}</td>
                <td>{ln.discount_toman ? formatToman(ln.discount_toman) : '—'}</td>
                <td>{formatToman(ln.line_total_toman)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card stack">
        <div className="row" style={{ justifyContent: 'space-between' }}><span>جمع جزء</span><span>{formatToman(q.subtotal_toman)}</span></div>
        {q.manual_discount_toman > 0 && (
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span>تخفیف توافقی{q.manual_discount_reason ? ` (${q.manual_discount_reason})` : ''}</span>
            <span>− {formatToman(q.manual_discount_toman)}</span>
          </div>
        )}
        {q.discount_code_toman > 0 && (
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span>کد {q.discount_code}</span>
            <span>− {formatToman(q.discount_code_toman)}</span>
          </div>
        )}
        <div className="row" style={{ justifyContent: 'space-between' }}><strong>مبلغ نهایی</strong><strong className="price">{formatToman(q.total_toman)}</strong></div>
      </div>

      {q.status === 'sent' && (
        <div className="card stack">
          <label className="label" htmlFor="qcode">کد تخفیف</label>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            <input id="qcode" className="input" dir="ltr" value={code} onChange={(e) => setCode(e.target.value)} />
            <button type="button" className="btn secondary" disabled={busy || !code.trim()} onClick={() => act('/apply-code', { code })}>اعمال</button>
            {q.discount_code ? <button type="button" className="btn ghost sm" disabled={busy} onClick={() => act('/clear-code')}>حذف کد</button> : null}
          </div>
          <button type="button" className="btn lg" disabled={busy} onClick={() => router.push(`/checkout?quote_id=${q.id}`)}>
            تأیید و افزودن به سبد
          </button>
          <label className="label" htmlFor="chnote">درخواست تغییر</label>
          <textarea id="chnote" className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          <button type="button" className="btn secondary" disabled={busy || !note.trim()} onClick={() => act('/request-changes', { note })}>ارسال درخواست تغییر</button>
        </div>
      )}
      {q.status === 'expired' && (
        <div className="card stack">
          <p>اعتبار این پیش‌فاکتور به پایان رسیده است. می‌توانید تمدید با قیمت‌های به‌روز را درخواست کنید.</p>
          <button type="button" className="btn" disabled={busy || !!q.renewal_requested_at} onClick={() => act('/request-renewal')}>
            {q.renewal_requested_at ? 'درخواست تمدید ثبت شد' : 'درخواست تمدید'}
          </button>
        </div>
      )}
      {q.converted_order_id ? <Link href={`/account/orders/${q.converted_order_id}`}>سفارش مرتبط #{q.converted_order_id}</Link> : null}
      <Link className="btn secondary sm" href={`/account/quotes/${q.id}/print`}>نسخه قابل چاپ</Link>
    </div>
  );
}
