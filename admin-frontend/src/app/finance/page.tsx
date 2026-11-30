'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
/** Phase 3b: seller balances, platform share, refunds due, ledger rows and per-order allocation check. */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { type Entry, PARTY_FA, STATUS_FA, badgeOf, signedToman } from '@/lib/finance';

type Bal = { vendor_id: number; vendor_name_fa: string; pending: number; payable: number; in_payout: number; paid: number };
type Summary = { vendors: Bal[]; platform_total_toman: number; refunds_due_toman: number; refunds_due_count: number; rules: { payable_after_days: number; min_payout_toman: number } };
type Alloc = { order_id: number; entries: Entry[]; balance: Record<string, number>; paid_toman: number; balanced: boolean };

export default function FinancePage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [sum, setSum] = useState<Summary | null>(null);
  const [rows, setRows] = useState<Entry[]>([]);
  const [f, setF] = useState({ vendor_id: '', order_id: '', party: '', status: '', channel: '' });
  const [alloc, setAlloc] = useState<Alloc | null>(null);
  const [busy, setBusy] = useState(false);
  const err = (e: unknown) => toast.push(String((e as Error).message || e), 'danger');

  async function load(ff = f) {
    setSum(await api<Summary>(`/payments/admin/finance/summary${ff.channel ? '?channel=' + ff.channel : ''}`));
    const q = new URLSearchParams(Object.entries(ff).filter(([, v]) => v) as [string, string][]);
    setRows((await api<{ entries: Entry[] }>(`/payments/admin/finance/entries?${q}`)).entries);
  }
  useEffect(() => { if (ready) load().catch(err); }, [ready]); // eslint-disable-line

  async function sync() {
    setBusy(true);
    try {
      const r = await api<{ synced?: number; orders?: number }>(`/payments/admin/finance/sync`, { method: 'POST' });
      toast.push(`دفتر به‌روز شد (${(r.orders ?? r.synced ?? 0).toLocaleString('fa-IR')} سفارش)`, 'ok');
      await load();
    } catch (e) { err(e); } finally { setBusy(false); }
  }
  async function openOrder(id: number) {
    try { setAlloc(await api<Alloc>(`/payments/admin/finance/orders/${id}`)); } catch (e) { err(e); }
  }

  if (!ready || !sum) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>دفتر مالی فروشندگان</h1>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <Link className="btn secondary sm" href="/finance/payouts">دسته‌های واریز</Link>
          <Link className="btn secondary sm" href="/finance/refunds">بازپرداخت‌ها{sum.refunds_due_count ? ` (${sum.refunds_due_count.toLocaleString('fa-IR')})` : ''}</Link>
          <button type="button" className="btn sm" disabled={busy} onClick={sync}>{busy ? '…' : 'همگام‌سازی با سفارش‌ها'}</button>
        </div>
      </div>
      <details className="muted"><summary>بیشتر بدانید</summary><p>
        سهم فروشنده {sum.rules.payable_after_days.toLocaleString('fa-IR')} روز پس از تحویل (بدون مرجوعی باز) قابل تسویه می‌شود؛ حداقل مبلغ واریز {signedToman(sum.rules.min_payout_toman)} (پیش‌فرض‌های محیط توسعه).
        کمیسیون فقط روی مبلغ کالاست و کارمزد ثابت خدمات به ازای هر سفارش انبار/ارسال فروشگاه کسر می‌شود.
      </p></details>
      <div className="grid" style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
        <div className="card"><div className="muted">سهم فروشگاه (کل)</div><b>{signedToman(sum.platform_total_toman)}</b></div>
        <div className="card"><div className="muted">قابل تسویهٔ فروشندگان</div><b>{signedToman(sum.vendors.reduce((a, v) => a + v.payable, 0))}</b></div>
        <div className="card"><div className="muted">بازپرداخت معوق مشتری</div><b>{signedToman(sum.refunds_due_toman)}</b></div>
      </div>
      <section className="card table-wrap" aria-labelledby="fin-v">
        <h2 id="fin-v" style={{ marginTop: 0, fontSize: '1.05rem' }}>موجودی فروشندگان</h2>
        {sum.vendors.length === 0 ? <p className="muted">هنوز ردیفی ثبت نشده است.</p> : (
          <ResponsiveTable className="table" tabIndex={0} aria-labelledby="fin-v">
            <thead><tr><th scope="col">فروشنده</th><th scope="col">در انتظار مهلت</th><th scope="col">قابل تسویه</th><th scope="col">در دستهٔ واریز</th><th scope="col">پرداخت‌شده</th></tr></thead>
            <tbody>{sum.vendors.map((v) => (
              <tr key={v.vendor_id}>
                <td><button type="button" className="linklike" onClick={() => { const nf = { ...f, vendor_id: String(v.vendor_id) }; setF(nf); load(nf).catch(err); }}>{v.vendor_name_fa || `فروشنده #${v.vendor_id.toLocaleString('fa-IR')}`}</button></td>
                <td>{signedToman(v.pending)}</td><td><b>{signedToman(v.payable)}</b></td><td>{signedToman(v.in_payout)}</td><td>{signedToman(v.paid)}</td>
              </tr>))}</tbody>
          </ResponsiveTable>)}
      </section>
      <section className="card stack" aria-labelledby="fin-e">
        <h2 id="fin-e" style={{ margin: 0, fontSize: '1.05rem' }}>ردیف‌های دفتر</h2>
        <form className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); load().catch(err); }}>
          <label className="stack" style={{ gap: 2 }}><span className="label">شناسهٔ فروشنده</span>
            <input className="input" inputMode="numeric" dir="ltr" value={f.vendor_id} onChange={(e) => setF({ ...f, vendor_id: e.target.value.replace(/\D/g, '') })} /></label>
          <label className="stack" style={{ gap: 2 }}><span className="label">شمارهٔ سفارش</span>
            <input className="input" inputMode="numeric" dir="ltr" value={f.order_id} onChange={(e) => setF({ ...f, order_id: e.target.value.replace(/\D/g, '') })} /></label>
          <label className="stack" style={{ gap: 2 }}><span className="label">طرف حساب</span>
            <select className="input" value={f.party} onChange={(e) => setF({ ...f, party: e.target.value })}>
              <option value="">همه</option>{Object.entries(PARTY_FA).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <label className="stack" style={{ gap: 2 }}><span className="label">وضعیت</span>
            <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
              <option value="">همه</option>{['pending', 'payable', 'in_payout', 'paid', 'booked', 'refund_due', 'refunded', 'void'].map((k) => <option key={k} value={k}>{STATUS_FA[k]}</option>)}</select></label>
          <label className="stack"><span className="label">کانال فروش</span>
            <select className="input" value={f.channel} onChange={(event) => setF({ ...f, channel: event.target.value })}>
              <option value="">همه</option><option value="retail">خرده</option><option value="wholesale">عمده</option>
            </select>
          </label>
          <button className="btn secondary" type="submit">نمایش</button>
        </form>
        <div className="table-wrap">
          <ResponsiveTable className="table" tabIndex={0} aria-labelledby="fin-e">
            <thead><tr><th scope="col">سفارش</th><th scope="col">طرف</th><th scope="col">کانال</th><th scope="col">شرح</th><th scope="col">مبلغ</th><th scope="col">وضعیت</th><th scope="col">قابل تسویه از</th></tr></thead>
            <tbody>{rows.map((e) => (
              <tr key={e.id}>
                <td><button type="button" className="linklike" onClick={() => openOrder(e.order_id)}>#{e.order_id.toLocaleString('fa-IR')}</button></td>
                <td>{PARTY_FA[e.party]}{e.vendor_id && e.party === 'vendor' ? ` #${e.vendor_id.toLocaleString('fa-IR')}` : ''}</td>
                <td>{e.channel === 'wholesale' ? 'عمده' : 'خرده'}</td>
                <td>{e.kind_fa}{e.reference ? <span className="muted"> · {e.reference}</span> : null}</td>
                <td dir="ltr" style={{ textAlign: 'right' }}>{signedToman(e.amount_toman)}</td>
                <td><span className={badgeOf(e.status)}>{STATUS_FA[e.status] || e.status}</span></td>
                <td>{e.payable_at ? formatJalali(e.payable_at) : '—'}</td>
              </tr>))}</tbody>
          </ResponsiveTable>
          {rows.length === 0 && <p className="muted">ردیفی پیدا نشد.</p>}
        </div>
      </section>
      {alloc && (
        <section className="card stack" aria-labelledby="fin-a" aria-live="polite">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2 id="fin-a" style={{ margin: 0, fontSize: '1.05rem' }}>تقسیم پول سفارش #{alloc.order_id.toLocaleString('fa-IR')}</h2>
            <button type="button" className="btn secondary sm" onClick={() => setAlloc(null)}>بستن</button>
          </div>
          <div>{alloc.balanced
            ? <span className="badge ok">تراز است: جمع سهم‌ها = مبلغ پرداختی ({signedToman(alloc.paid_toman)})</span>
            : <span className="badge danger">ناتراز: جمع {signedToman(alloc.balance.total || 0)} ≠ پرداختی {signedToman(alloc.paid_toman)}</span>}</div>
          <ul style={{ margin: 0 }}>{alloc.entries.map((e) => <li key={e.id}>{PARTY_FA[e.party]} — {e.kind_fa}: <span dir="ltr">{signedToman(e.amount_toman)}</span> <span className="muted">({STATUS_FA[e.status] || e.status})</span></li>)}</ul>
        </section>
      )}
    </div>
  );
}
