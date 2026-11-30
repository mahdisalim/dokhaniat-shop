'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
/** Phase 3a: daily reconciliation of verified gateway payments against orders marked paid (Tehran days). */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatToman, formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Item = { order_id: number; payment_id?: number; payment_ids?: number[]; total_toman?: number; amount_toman?: number; expected?: number; verified?: number | null; note?: string };
type Summary = {
  day: string; payments: number; orders: number; payments_toman: number; orders_toman: number; problems: number;
  payment_without_order: Item[]; order_without_payment: Item[]; amount_mismatch: Item[]; duplicates: Item[]; needs_refund: Item[];
};
type Run = { id: number; day: string; ok: boolean; run_by: string; updated_at: string | null; summary: Summary };

const KINDS: [keyof Summary, string, string][] = [
  ['needs_refund', 'نیازمند بازپرداخت', 'پول گرفته شده ولی سفارش قبلاً لغو/منقضی یا پرداخت تکراری بوده است.'],
  ['duplicates', 'پرداخت تکراری', 'برای یک سفارش بیش از یک پرداخت موفق ثبت شده است.'],
  ['amount_mismatch', 'مغایرت مبلغ', 'مبلغ تأییدشدهٔ درگاه با مبلغ سفارش یکی نیست.'],
  ['payment_without_order', 'پرداخت بدون سفارش پرداخت‌شده', 'درگاه پرداخت را تأیید کرده ولی سفارش در این روز پرداخت‌شده ثبت نشده است.'],
  ['order_without_payment', 'سفارش پرداخت‌شده بدون پرداخت', 'سفارش «پرداخت‌شده» است ولی پرداخت تأییدشده‌ای برایش پیدا نشد.'],
];
const fa = (n: number) => n.toLocaleString('fa-IR');
const jd = (day: string) => formatJalali(`${day}T12:00:00`);

export default function ReconciliationPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [runs, setRuns] = useState<Run[]>([]);
  const [day, setDay] = useState('');
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<number | null>(null);

  async function load() {
    const r = await api<{ runs: Run[] }>('/payments/admin/reconciliation');
    setRuns(r.runs || []);
    setSel((s) => s ?? (r.runs?.[0]?.id ?? null));
  }
  useEffect(() => { if (ready) load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line

  async function run() {
    setBusy(true);
    try {
      const r = await api<Run>(`/payments/admin/reconciliation/run${day ? `?day=${day}` : ''}`, { method: 'POST' });
      toast.push(r.ok ? 'تطبیق انجام شد؛ مغایرتی نبود' : `تطبیق انجام شد؛ ${fa(r.summary.problems)} مغایرت`, r.ok ? 'ok' : 'danger');
      setSel(r.id);
      await load();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }

  if (!ready) return <p className="muted">…</p>;
  const cur = runs.find((r) => r.id === sel);
  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>تطبیق روزانهٔ پرداخت‌ها</h1>
        <Link className="muted" href="/payments">همهٔ پرداخت‌ها ←</Link>
      </div>
      <section className="card stack">
        <p className="muted" style={{ margin: 0 }}>
          هر روز (به وقت تهران) پرداخت‌های تأییدشدهٔ درگاه با سفارش‌های پرداخت‌شده مقایسه می‌شود. مغایرت‌ها به هشدارهای مدیر هم می‌روند.
          بازپرداخت‌ها در صفحهٔ «بازپرداخت به مشتری» ثبت می‌شوند.
        </p>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <label className="stack" style={{ gap: 2 }}><span className="label">روز (میلادی، خالی = امروز)</span>
            <input className="input" type="date" dir="ltr" value={day} onChange={(e) => setDay(e.target.value)} /></label>
          <button type="button" className="btn" disabled={busy} onClick={run}>{busy ? '…' : 'اجرای تطبیق'}</button>
        </div>
      </section>
      {runs.length > 0 && (
        <div className="card table-wrap">
          <ResponsiveTable className="table">
            <thead><tr><th>روز</th><th>نتیجه</th><th>پرداخت‌ها</th><th>سفارش‌ها</th><th>مبلغ درگاه</th><th>مبلغ سفارش‌ها</th><th scope="col">عملیات</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} aria-selected={r.id === sel}>
                  <td>{jd(r.day)}</td>
                  <td>{r.ok ? <span className="badge ok">بدون مغایرت</span> : <span className="badge danger">{fa(r.summary.problems)} مغایرت</span>}</td>
                  <td>{fa(r.summary.payments)}</td>
                  <td>{fa(r.summary.orders)}</td>
                  <td>{formatToman(r.summary.payments_toman)}</td>
                  <td>{formatToman(r.summary.orders_toman)}</td>
                  <td><button type="button" className="btn sm ghost" onClick={() => setSel(r.id)} aria-pressed={r.id === sel}>جزئیات</button></td>
                </tr>
              ))}
            </tbody>
          </ResponsiveTable>
        </div>
      )}
      {!runs.length && <p className="muted">هنوز تطبیقی اجرا نشده است.</p>}
      {cur && (
        <section className="card stack" aria-label={`جزئیات ${jd(cur.day)}`}>
          <h2 style={{ margin: 0, fontSize: '1.05rem' }}>جزئیات {jd(cur.day)} <span className="muted" style={{ fontSize: 12 }}>· {cur.run_by}</span></h2>
          {cur.ok && <p className="muted" style={{ margin: 0 }}>همه‌چیز با هم می‌خواند.</p>}
          {KINDS.map(([k, title, help]) => {
            const items = (cur.summary[k] as Item[]) || [];
            if (!items.length) return null;
            return (
              <div key={k} className="stack" style={{ gap: 4 }}>
                <h3 style={{ margin: 0, fontSize: '.95rem' }}>{title} <span className="badge danger">{fa(items.length)}</span></h3>
                <p className="muted" style={{ margin: 0, fontSize: 13 }}>{help}</p>
                <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                  {items.map((x, i) => (
                    <li key={i}>
                      <Link href={`/orders/${x.order_id}`}>سفارش #{fa(x.order_id)}</Link>
                      {x.payment_id ? ` · پرداخت #${fa(x.payment_id)}` : ''}
                      {x.payment_ids?.length ? ` · پرداخت‌ها: ${x.payment_ids.map(fa).join('، ')}` : ''}
                      {x.expected !== undefined ? ` · مورد انتظار ${formatToman(x.expected)} / تأییدشده ${x.verified == null ? '—' : formatToman(x.verified)}` : ''}
                      {x.amount_toman !== undefined ? ` · ${formatToman(x.amount_toman)}` : ''}
                      {x.total_toman !== undefined ? ` · ${formatToman(x.total_toman)}` : ''}
                      {x.note ? ` · ${x.note}` : ''}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </section>
      )}
    </div>
  );
}
