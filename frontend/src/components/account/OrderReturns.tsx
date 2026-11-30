'use client';
import { useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import type { Eligibility, ReturnRequest } from '@/lib/delivery';

function ReturnPolicy({ eligibility }: { eligibility: Eligibility }) {
  return (
    <div className="ret-policy">
      <p className="muted">تا {eligibility.window_days.toLocaleString('fa-IR')} روز بعد از تحویل، برای کالای آسیب‌دیده یا اشتباه</p>
      <details>
        <summary>شرایط کامل</summary>
        <p className="muted">{eligibility.policy_fa}</p>
      </details>
    </div>
  );
}

/** Phase 2b returns: request per seller parcel (approved reasons only), add return tracking, escalate a seller rejection once. */
export default function OrderReturns({ orderId, elig, returns, onChange }: {
  orderId: number; elig: Eligibility | null; returns: ReturnRequest[]; onChange: () => void;
}) {
  const toast = useToast();
  const [open, setOpen] = useState<number | null>(null);
  const [reason, setReason] = useState('');
  const [text, setText] = useState('');
  const [opened, setOpened] = useState(true);
  const [qty, setQty] = useState<Record<number, number>>({});
  const [busy, setBusy] = useState(false);
  const [track, setTrack] = useState<Record<number, string>>({});
  const [esc, setEsc] = useState<Record<number, string>>({});

  const eligible = (elig?.suborders || []).filter((s) => s.eligible);
  if (!returns.length && !eligible.length) {
    const why = (elig?.suborders || []).find((s) => s.reason_fa)?.reason_fa;
    return elig ? (
      <section className="card stack" aria-labelledby="ret-title">
        <h2 id="ret-title" className="account-section-title">مرجوعی</h2>
        <p className="muted" style={{ margin: 0 }}>{why || 'موردی برای مرجوعی وجود ندارد.'}</p>
        <ReturnPolicy eligibility={elig} />
      </section>
    ) : null;
  }

  function start(vo: number) {
    setOpen(vo); setReason(''); setText(''); setOpened(true); setQty({});
  }

  async function submit(vo: number) {
    const sub = eligible.find((s) => s.vendor_order_id === vo);
    if (!sub) return;
    const items = sub.items.filter((i) => (qty[i.order_item_id] || 0) > 0).map((i) => ({ order_item_id: i.order_item_id, qty: qty[i.order_item_id] }));
    if (!reason) { toast.push('دلیل مرجوعی را انتخاب کنید', 'danger'); return; }
    if (!items.length) { toast.push('دست‌کم یک کالا انتخاب کنید', 'danger'); return; }
    setBusy(true);
    try {
      await api(`/orders/orders/${orderId}/returns`, { method: 'POST', body: JSON.stringify({ vendor_order_id: vo, reason_code: reason, reason_text: text, opened, items }) });
      toast.push('درخواست مرجوعی ثبت شد', 'ok');
      setOpen(null);
      onChange();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }

  async function act(path: string, body: object) {
    setBusy(true);
    try { await api(path, { method: 'POST', body: JSON.stringify(body) }); onChange(); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }

  return (
    <section className="card stack" aria-labelledby="ret-title">
      <h2 id="ret-title" className="account-section-title">مرجوعی</h2>
      {elig ? <ReturnPolicy eligibility={elig} /> : null}
      {returns.map((r) => (
        <div key={r.id} className="ret-card">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
            <strong>مرجوعی #{r.id.toLocaleString('fa-IR')} — {r.reason_fa}</strong>
            <span className="badge">{r.status_fa}</span>
          </div>
          <div className="muted" style={{ fontSize: 13 }}>{r.items.map((i) => `${i.name_fa} × ${i.qty.toLocaleString('fa-IR')}`).join('، ')}{r.created_at ? ` — ${formatJalali(r.created_at)}` : ''}</div>
          <div className="muted" style={{ fontSize: 13 }}>بررسی توسط: {r.decider === 'vendor' && r.status !== 'escalated' ? 'فروشنده' : 'پشتیبانی فروشگاه'}</div>
          {r.decision_note ? <div><span className="muted">توضیح:</span> {r.decision_note}</div> : null}
          {r.cost_bearer_fa ? <div style={{ fontSize: 14 }}><span className="muted">هزینهٔ ارسال برگشت با:</span> {r.cost_bearer_fa}</div> : null}
          {r.refund_toman && r.resolution === 'refund' ? <div style={{ fontSize: 14 }}><span className="muted">مبلغ بازپرداخت:</span> {formatToman(r.refund_toman)} تومان{r.refund_reference ? ` — پیگیری: ${r.refund_reference}` : ''}</div> : null}
          {r.return_tracking ? <div style={{ fontSize: 14 }}><span className="muted">کد رهگیری ارسال برگشت:</span> <span dir="ltr">{r.return_tracking}</span></div> : null}
          {r.status === 'approved' ? (
            <div className="row" style={{ flexWrap: 'wrap' }}>
              <label className="label" htmlFor={`rt-${r.id}`} style={{ flexBasis: '100%' }}>کد رهگیری مرسولهٔ برگشتی</label>
              <input id={`rt-${r.id}`} className="input" dir="ltr" style={{ flex: '1 1 180px' }} value={track[r.id] || ''} onChange={(e) => setTrack({ ...track, [r.id]: e.target.value })} />
              <button type="button" className="btn secondary sm" disabled={busy || (track[r.id] || '').trim().length < 3}
                onClick={() => act(`/orders/returns/${r.id}/tracking`, { return_tracking: (track[r.id] || '').trim() })}>ثبت</button>
            </div>
          ) : null}
          {r.status === 'rejected' && r.decider === 'vendor' && !r.escalated ? (
            <details className="dlv-more">
              <summary>با این تصمیم موافق نیستم (پیگیری با پشتیبانی)</summary>
              <div className="stack">
                <label className="label" htmlFor={`esc-${r.id}`}>توضیح شما</label>
                <textarea id={`esc-${r.id}`} className="input" rows={3} value={esc[r.id] || ''} onChange={(e) => setEsc({ ...esc, [r.id]: e.target.value })} />
                <button type="button" className="btn secondary sm" disabled={busy || (esc[r.id] || '').trim().length < 5}
                  onClick={() => act(`/orders/returns/${r.id}/escalate`, { note: (esc[r.id] || '').trim() })}>ارسال به پشتیبانی</button>
                <span className="muted" style={{ fontSize: 13 }}>پیگیری فقط یک بار ممکن است و تصمیم پشتیبانی نهایی است.</span>
              </div>
            </details>
          ) : null}
        </div>
      ))}
      {eligible.map((s) => (
        <div key={s.vendor_order_id} className="ret-card">
          {open !== s.vendor_order_id ? (
            <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
              <span>{s.vendor_name_fa || 'فروشنده'}{s.window_until ? <span className="muted" style={{ fontSize: 13 }}> — مهلت تا {formatJalali(s.window_until)}</span> : null}</span>
              <button type="button" className="btn secondary sm" onClick={() => start(s.vendor_order_id)}>درخواست مرجوعی</button>
            </div>
          ) : (
            <form className="ret-form" onSubmit={(e) => { e.preventDefault(); submit(s.vendor_order_id); }}>
              <strong>مرجوعی از {s.vendor_name_fa || 'فروشنده'}</strong>
              <fieldset className="ret-items" style={{ border: 0, padding: 0, margin: 0 }}>
                <legend className="label">کدام کالاها؟</legend>
                {s.items.map((i) => (
                  <div key={i.order_item_id} className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
                    <label style={{ flex: 1 }}>
                      <input type="checkbox" checked={(qty[i.order_item_id] || 0) > 0} disabled={!i.returnable_qty}
                        onChange={(e) => setQty({ ...qty, [i.order_item_id]: e.target.checked ? i.returnable_qty : 0 })} />
                      {i.name_fa}
                    </label>
                    {(qty[i.order_item_id] || 0) > 0 && i.returnable_qty > 1 ? (
                      <input aria-label={`تعداد ${i.name_fa}`} className="input ret-qty" type="number" inputMode="numeric" min={1} max={i.returnable_qty}
                        value={qty[i.order_item_id]} onChange={(e) => setQty({ ...qty, [i.order_item_id]: Math.max(1, Math.min(i.returnable_qty, Number(e.target.value) || 1)) })} />
                    ) : null}
                  </div>
                ))}
              </fieldset>
              <div>
                <label className="label" htmlFor={`rr-${s.vendor_order_id}`}>دلیل</label>
                <select id={`rr-${s.vendor_order_id}`} className="input" value={reason} onChange={(e) => setReason(e.target.value)} required>
                  <option value="">انتخاب کنید</option>
                  {s.reasons.map((x) => <option key={x.code} value={x.code}>{x.label_fa}</option>)}
                </select>
                {s.pickup_visible_rule ? <div className="muted" style={{ fontSize: 13 }}>در تحویل حضوری، ایراد ظاهری باید هنگام تحویل ثبت شده باشد؛ اینجا فقط ایرادهای پنهان قابل ثبت است.</div> : null}
              </div>
              {s.reasons.find((x) => x.code === reason)?.sealed_only ? (
                <label className="ret-check"><input type="checkbox" checked={!opened} onChange={(e) => setOpened(!e.target.checked)} /> بسته باز نشده و پلمب است</label>
              ) : null}
              <div>
                <label className="label" htmlFor={`rx-${s.vendor_order_id}`}>توضیح (اختیاری)</label>
                <textarea id={`rx-${s.vendor_order_id}`} className="input" rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
              </div>
              <div className="row">
                <button type="button" className="btn secondary" onClick={() => setOpen(null)}>انصراف</button>
                <button type="submit" className="btn" disabled={busy}>ثبت درخواست</button>
              </div>
            </form>
          )}
        </div>
      ))}
    </section>
  );
}
