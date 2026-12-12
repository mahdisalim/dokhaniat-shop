'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
/** Phase 3b: manual payout batches → CSV for the bank → bank reference per seller. */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api, authFetch } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useConfirm } from '@/context/ConfirmContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { BREAK_FA, type Payout, STATUS_FA, badgeOf, signedToman } from '@/lib/finance';

export default function PayoutsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const confirm = useConfirm();
  const [list, setList] = useState<Payout[]>([]);
  const [cur, setCur] = useState<Payout | null>(null);
  const [note, setNote] = useState('');
  const [refs, setRefs] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const err = (e: unknown) => toast.push(String((e as Error).message || e), 'danger');

  async function load(open?: number) {
    const r = await api<{ payouts: Payout[] }>('/payments/admin/payouts');
    setList(r.payouts);
    const id = open ?? cur?.id ?? r.payouts[0]?.id;
    setCur(id ? await api<Payout>(`/payments/admin/payouts/${id}`) : null);
  }
  useEffect(() => { if (ready) load().catch(err); }, [ready]); // eslint-disable-line

  async function create() {
    if (!(await confirm({ title: 'ساخت دستهٔ واریز', message: 'همهٔ موجودی‌های قابل تسویه در یک دستهٔ واریز جدید قرار می‌گیرند.', confirmLabel: 'ساخت دسته' }))) return;
    setBusy(true);
    try {
      const p = await api<Payout>('/payments/admin/payouts', { method: 'POST', body: JSON.stringify({ note }) });
      toast.push(`دستهٔ #${p.id.toLocaleString('fa-IR')} با ${p.items_count.toLocaleString('fa-IR')} فروشنده ساخته شد`, 'ok');
      setNote(''); await load(p.id);
    } catch (e) { err(e); } finally { setBusy(false); }
  }
  async function csv(p: Payout) {
    try {
      const res = await authFetch(`/payments/admin/payouts/${p.id}/csv`);
      if (!res.ok) throw new Error('دریافت فایل ناموفق بود');
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = url; a.download = `payout-${p.id}.csv`; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      await load(p.id);
    } catch (e) { err(e); }
  }
  async function markPaid(p: Payout, itemId: number) {
    const ref = (refs[itemId] || '').trim();
    if (ref.length < 3) { toast.push('شمارهٔ پیگیری بانک را وارد کنید', 'danger'); return; }
    setBusy(true);
    try {
      setCur(await api<Payout>(`/payments/admin/payouts/${p.id}/items/${itemId}/paid`, { method: 'POST', body: JSON.stringify({ bank_reference: ref }) }));
      toast.push('واریز ثبت شد', 'ok'); await load(p.id);
    } catch (e) { err(e); } finally { setBusy(false); }
  }
  async function cancel(p: Payout) {
    if (!(await confirm({ title: 'لغو دستهٔ واریز', message: 'ردیف‌های پرداخت‌نشدهٔ این دسته لغو و موجودی‌شان دوباره «قابل تسویه» می‌شود.', danger: true, confirmLabel: 'لغو دسته' }))) return;
    try { setCur(await api<Payout>(`/payments/admin/payouts/${p.id}/cancel`, { method: 'POST' })); await load(p.id); } catch (e) { err(e); }
  }

  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>دسته‌های واریز به فروشندگان</h1>
        <Link className="muted" href="/finance">← دفتر مالی</Link>
      </div>
      <section className="card stack">
        <p className="muted" style={{ margin: 0 }}>
          واریز دستی است: دسته بسازید، فایل CSV (شبا و مبلغ هر فروشنده) را در سامانهٔ بانک بارگذاری کنید، سپس شمارهٔ پیگیری بانک هر ردیف را ثبت کنید.
          شبا فقط هنگام ساخت فایل از سرویس فروشندگان خوانده می‌شود و این‌جا ذخیره نمی‌شود.
        </p>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <label className="stack" style={{ gap: 2, flex: '1 1 220px' }}><span className="label">یادداشت (اختیاری)</span>
            <input className="input" maxLength={255} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <button type="button" className="btn" disabled={busy} onClick={create}>ساخت دستهٔ واریز</button>
        </div>
      </section>
      {list.length > 0 && (
        <div className="card table-wrap">
          <ResponsiveTable className="table" tabIndex={0} aria-label="دسته‌های واریز">
            <thead><tr><th scope="col">دسته</th><th scope="col">تاریخ</th><th scope="col">فروشندگان</th><th scope="col">جمع</th><th scope="col">وضعیت</th><th scope="col"><span className="sr-only">باز کردن</span></th></tr></thead>
            <tbody>{list.map((p) => (
              <tr key={p.id} aria-selected={p.id === cur?.id}>
                <td>#{p.id.toLocaleString('fa-IR')}</td><td>{p.created_at ? formatJalali(p.created_at) : '—'}</td>
                <td>{p.items_count.toLocaleString('fa-IR')}</td><td>{signedToman(p.total_toman)}</td>
                <td><span className={badgeOf(p.status)}>{STATUS_FA[p.status] || p.status}</span></td>
                <td><button type="button" className="btn secondary sm" onClick={() => load(p.id).catch(err)}>جزئیات</button></td>
              </tr>))}</tbody>
          </ResponsiveTable>
        </div>
      )}
      {cur && (
        <section className="card stack" aria-labelledby="po-d">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <h2 id="po-d" style={{ margin: 0, fontSize: '1.05rem' }}>دستهٔ #{cur.id.toLocaleString('fa-IR')} — {signedToman(cur.total_toman)}</h2>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn secondary sm" onClick={() => csv(cur)}>دریافت CSV بانک</button>
              {cur.status === 'draft' && <button type="button" className="btn danger sm" onClick={() => cancel(cur)}>لغو ردیف‌های پرداخت‌نشده</button>}
            </div>
          </div>
          {cur.note && <div className="muted">{cur.note}</div>}
          <div className="muted">ساخته‌شده توسط {cur.created_by || '—'}{cur.exported_at ? ` · آخرین دریافت فایل ${formatJalali(cur.exported_at)}` : ''}</div>
          <div className="table-wrap">
            <ResponsiveTable className="table fin-items" tabIndex={0} aria-labelledby="po-d">
              <thead><tr><th scope="col">فروشنده</th><th scope="col">مبلغ واریز</th><th scope="col">جزئیات</th><th scope="col">وضعیت</th><th scope="col">شمارهٔ پیگیری بانک</th></tr></thead>
              <tbody>{(cur.items || []).map((i) => (
                <tr key={i.id}>
                  <td>{i.vendor_name_fa || `فروشنده #${i.vendor_id.toLocaleString('fa-IR')}`}</td>
                  <td><b>{signedToman(i.amount_toman)}</b></td>
                  <td><ul style={{ margin: 0, paddingInlineStart: 16 }}>{BREAK_FA.filter(([k]) => i.breakdown?.[k]).map(([k, l]) => <li key={k}>{l}: <span dir="ltr">{signedToman(i.breakdown[k])}</span></li>)}</ul></td>
                  <td><span className={badgeOf(i.status)}>{STATUS_FA[i.status] || i.status}</span></td>
                  <td>{i.status === 'pending' ? (
                    <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                      <label className="sr-only" htmlFor={`ref-${i.id}`}>شمارهٔ پیگیری بانک برای {i.vendor_name_fa || i.vendor_id}</label>
                      <input id={`ref-${i.id}`} className="input" dir="ltr" maxLength={128} value={refs[i.id] || ''} onChange={(e) => setRefs({ ...refs, [i.id]: e.target.value })} />
                      <button type="button" className="btn sm" disabled={busy} onClick={() => markPaid(cur, i.id)}>ثبت واریز</button>
                    </div>) : <span dir="ltr">{i.bank_reference || '—'}</span>}</td>
                </tr>))}</tbody>
            </ResponsiveTable>
          </div>
        </section>
      )}
    </div>
  );
}
