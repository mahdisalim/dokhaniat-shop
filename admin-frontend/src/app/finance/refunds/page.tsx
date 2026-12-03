'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
/** Phase 3b: money owed back to customers (sub-order cancelled after payment, late/duplicate gateway payments). */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { type Entry, STATUS_FA, badgeOf, signedToman } from '@/lib/finance';

type Pay = { id: number; order_id: number; amount_toman: number; status: string; note: string; created_at: string | null };
const PAY_FA: Record<string, string> = { paid_needs_refund: 'بازپرداخت معوق', refunded: 'بازپرداخت‌شده' };

export default function RefundsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [ledger, setLedger] = useState<Entry[]>([]);
  const [pays, setPays] = useState<Pay[]>([]);
  const [refs, setRefs] = useState<Record<string, string>>({});
  const err = (e: unknown) => toast.push(String((e as Error).message || e), 'danger');
  async function load() {
    const r = await api<{ ledger: Entry[]; payments: Pay[] }>('/payments/admin/refunds');
    setLedger(r.ledger); setPays(r.payments);
  }
  useEffect(() => { if (ready) load().catch(err); }, [ready]); // eslint-disable-line
  async function done(kind: 'entries' | 'payments', id: number) {
    const ref = (refs[`${kind}-${id}`] || '').trim();
    if (ref.length < 3) { toast.push('شمارهٔ پیگیری بازپرداخت را وارد کنید', 'danger'); return; }
    try { await api(`/payments/admin/refunds/${kind}/${id}/done`, { method: 'POST', body: JSON.stringify({ reference: ref }) }); toast.push('ثبت شد', 'ok'); await load(); }
    catch (e) { err(e); }
  }
  const RefInput = ({ k, label }: { k: string; label: string }) => (
    <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
      <label className="sr-only" htmlFor={`rf-${k}`}>{label}</label>
      <input id={`rf-${k}`} className="input" dir="ltr" maxLength={128} value={refs[k] || ''} onChange={(e) => setRefs((r) => ({ ...r, [k]: e.target.value }))} />
    </div>
  );
  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>بازپرداخت به مشتری</h1>
        <Link className="muted" href="/finance">← دفتر مالی</Link>
      </div>
      <p className="muted" style={{ margin: 0 }}>
        بازپرداخت فعلاً دستی است (درگاه آزمایشی). پس از واریز به مشتری، شمارهٔ پیگیری را ثبت کنید. بازپرداخت مرجوعی‌ها از صفحهٔ مرجوعی‌ها ثبت می‌شود و این‌جا فقط نمایش داده می‌شود.
        هزینهٔ بازپرداخت از سهم طرف مقصر (فروشنده/مشتری/فروشگاه) کسر می‌شود.
      </p>
      <section className="card table-wrap" aria-labelledby="rf-l">
        <h2 id="rf-l" style={{ marginTop: 0, fontSize: '1.05rem' }}>سفارش‌های لغوشده پس از پرداخت و مرجوعی‌ها</h2>
        {ledger.length === 0 ? <p className="muted">موردی نیست.</p> : (
          <ResponsiveTable className="table" tabIndex={0} aria-labelledby="rf-l">
            <thead><tr><th scope="col">سفارش</th><th scope="col">شرح</th><th scope="col">مبلغ</th><th scope="col">وضعیت</th><th scope="col">پیگیری</th></tr></thead>
            <tbody>{ledger.map((e) => (
              <tr key={e.id}>
                <td>#{e.order_id.toLocaleString('fa-IR')}{e.return_id ? <span className="muted"> · مرجوعی #{e.return_id.toLocaleString('fa-IR')}</span> : null}</td>
                <td>{e.kind_fa}</td><td>{signedToman(e.amount_toman)}</td>
                <td><span className={badgeOf(e.status)}>{STATUS_FA[e.status] || e.status}</span></td>
                <td>{e.status === 'refund_due' && !e.return_id ? (
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                    {RefInput({ k: `entries-${e.id}`, label: `شمارهٔ پیگیری بازپرداخت سفارش ${e.order_id}` })}
                    <button type="button" className="btn sm" onClick={() => done('entries', e.id)}>ثبت بازپرداخت</button>
                  </div>) : <span dir="ltr">{e.reference || '—'}</span>}</td>
              </tr>))}</tbody>
          </ResponsiveTable>)}
      </section>
      <section className="card table-wrap" aria-labelledby="rf-p">
        <h2 id="rf-p" style={{ marginTop: 0, fontSize: '1.05rem' }}>پرداخت‌های دیرهنگام یا تکراری درگاه</h2>
        {pays.length === 0 ? <p className="muted">موردی نیست.</p> : (
          <ResponsiveTable className="table" tabIndex={0} aria-labelledby="rf-p">
            <thead><tr><th scope="col">پرداخت</th><th scope="col">سفارش</th><th scope="col">مبلغ</th><th scope="col">تاریخ</th><th scope="col">وضعیت</th><th scope="col">پیگیری</th></tr></thead>
            <tbody>{pays.map((p) => (
              <tr key={p.id}>
                <td>#{p.id.toLocaleString('fa-IR')}</td><td>#{p.order_id.toLocaleString('fa-IR')}</td><td>{signedToman(p.amount_toman)}</td>
                <td>{p.created_at ? formatJalali(p.created_at) : '—'}</td>
                <td><span className={badgeOf(p.status === 'refunded' ? 'refunded' : 'refund_due')}>{PAY_FA[p.status] || p.status}</span></td>
                <td>{p.status === 'paid_needs_refund' ? (
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                    {RefInput({ k: `payments-${p.id}`, label: `شمارهٔ پیگیری بازپرداخت پرداخت ${p.id}` })}
                    <button type="button" className="btn sm" onClick={() => done('payments', p.id)}>ثبت بازپرداخت</button>
                  </div>) : <span className="muted">{p.note || '—'}</span>}</td>
              </tr>))}</tbody>
          </ResponsiveTable>)}
      </section>
    </div>
  );
}
