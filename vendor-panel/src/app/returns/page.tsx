'use client';
import { useCallback, useEffect, useState } from 'react';
import { faNum, toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';

type Ret = {
  id: number; order_id: number; vendor_order_id: number; status: string; status_fa: string; reason_fa: string; reason_text: string;
  opened: boolean; decider: string; resolution: string | null; at_fault_fa?: string; cost_bearer_fa?: string; return_tracking: string | null;
  refund_toman: number; decision_note: string | null; escalated: boolean; created_at: string | null;
  items: { name_fa: string; qty: number; unit_price_toman: number }[];
  history?: { to_fa: string; actor: string; note: string; created_at: string | null }[];
  actions: { action: string; label_fa: string }[];
};
const dt = (s?: string | null) => (s ? new Date(s).toLocaleDateString('fa-IR') : '');

function Card({ r, onDone }: { r: Ret; onDone: (m: string, err?: boolean) => void }) {
  const [note, setNote] = useState('');
  const [resolution, setResolution] = useState('refund');
  const [fault, setFault] = useState('vendor');
  const [busy, setBusy] = useState(false);
  async function decide(action: string) {
    if (action === 'reject' && !note.trim()) { onDone('دلیل رد را بنویسید', true); return; }
    setBusy(true);
    try {
      await vapi(`/returns/${r.id}/decision`, { method: 'POST', body: JSON.stringify({ action, note, resolution: action === 'approve' ? resolution : undefined, at_fault: action === 'approve' ? fault : undefined }) });
      onDone(`مرجوعی #${faNum(r.id)} به‌روز شد`);
    } catch (e) { onDone((e as Error).message, true); } finally { setBusy(false); }
  }
  const pending = r.actions.some((a) => a.action === 'approve');
  return (
    <section className="card stack" aria-labelledby={`r-${r.id}`}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <b id={`r-${r.id}`}>مرجوعی #{faNum(r.id)} — سفارش #{faNum(r.vendor_order_id)}</b>
        <span className={`vp-pill ${r.status}`}>{r.status_fa}</span>
      </div>
      <div><b>دلیل:</b> {r.reason_fa}{r.opened ? '' : ' (بستهٔ باز‌نشده)'} <span className="muted">{dt(r.created_at)}</span></div>
      {r.reason_text ? <div className="muted">{r.reason_text}</div> : null}
      <ul style={{ margin: 0 }}>{r.items.map((i, k) => <li key={k}>{i.name_fa} × {faNum(i.qty)} — {toman(i.unit_price_toman * i.qty)}</li>)}</ul>
      {r.escalated ? <Msg text="مشتری این مرجوعی را به پشتیبانی فروشگاه ارجاع داده است؛ تصمیم نهایی با فروشگاه است." /> : null}
      {r.decider !== 'vendor' ? <div className="muted">تصمیم این مرجوعی با فروشگاه است (روش ارسال فروشگاهی).</div> : null}
      {r.cost_bearer_fa ? <div><b>هزینهٔ ارسال برگشت و بازپرداخت با:</b> {r.cost_bearer_fa}</div> : null}
      {r.return_tracking ? <div><b>کد رهگیری ارسال برگشت:</b> <span dir="ltr">{r.return_tracking}</span></div> : null}
      {r.decision_note ? <div><b>یادداشت تصمیم:</b> {r.decision_note}</div> : null}
      {r.actions.length > 0 && (
        <div className="vp-ret">
          {pending && (
            <div className="vp-form">
              <div><label className="label" htmlFor={`res-${r.id}`}>در صورت تأیید</label>
                <select id={`res-${r.id}`} className="input" value={resolution} onChange={(e) => setResolution(e.target.value)}>
                  <option value="refund">بازپرداخت</option><option value="replace">تعویض</option>
                </select></div>
              <div><label className="label" htmlFor={`f-${r.id}`}>مقصر (پرداخت‌کنندهٔ هزینهٔ برگشت)</label>
                <select id={`f-${r.id}`} className="input" value={fault} onChange={(e) => setFault(e.target.value)}>
                  <option value="vendor">فروشنده</option><option value="customer">مشتری</option>
                </select></div>
            </div>
          )}
          <div><label className="label" htmlFor={`n-${r.id}`}>{pending ? 'یادداشت (برای رد الزامی است)' : 'یادداشت (اختیاری)'}</label>
            <input id={`n-${r.id}`} className="input" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          <div className="row">{r.actions.map((a) => (
            <button key={a.action} className={`btn ${a.action === 'reject' ? 'danger' : ''}`} disabled={busy} onClick={() => decide(a.action)}>{a.label_fa}</button>
          ))}</div>
        </div>
      )}
    </section>
  );
}

export default function ReturnsPage() {
  const { profile } = useVendor({ needApproved: true });
  const [rows, setRows] = useState<Ret[] | null>(null);
  const [filter, setFilter] = useState('open');
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const load = useCallback(() => {
    vapi<{ items: Ret[] }>(`/returns${filter ? `?status=${filter}` : ''}`).then((r) => setRows(r.items)).catch((e) => setMsg({ t: (e as Error).message, err: true }));
  }, [filter]);
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile, load]);
  async function resync() {
    try { await vapi('/returns/resync', { method: 'POST' }); load(); } catch (e) { setMsg({ t: (e as Error).message, err: true }); }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>مرجوعی‌ها</h1>
        <button className="btn secondary sm" onClick={resync}>به‌روزرسانی از سرور</button>
      </div>
      <p className="muted" style={{ margin: 0 }}>درخواست‌های مرجوعی فروشگاه را بررسی کنید.</p>
      <details className="muted"><summary>بیشتر بدانید</summary><p>مرجوعی فقط برای کالای آسیب‌دیده، اشتباه، ناقص، تاریخ‌گذشته یا غیراصل و در مهلت پس از تحویل پذیرفته می‌شود. اگر درخواستی را رد کنید، مشتری می‌تواند یک بار آن را به پشتیبانی فروشگاه ارجاع دهد. (⚖ در انتظار بررسی حقوقی)</p></details>
      <div className="row" role="group" aria-label="فیلتر">
        {[['open', 'باز'], ['', 'همه']].map(([v, l]) => <button key={v} className={`chip ${filter === v ? 'active' : ''}`} aria-pressed={filter === v} onClick={() => setFilter(v)}>{l}</button>)}
      </div>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      {rows === null ? <Loading /> : rows.length === 0 ? <Empty title={filter ? 'مرجوعی بازی ندارید' : 'هنوز مرجوعی ثبت نشده است'} /> :
        rows.map((r) => <Card key={r.id} r={r} onDone={(t, err) => { setMsg({ t, err }); if (!err) load(); }} />)}
    </div>
  );
}
