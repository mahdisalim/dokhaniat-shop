'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { faNum, toman, vapi } from '@/lib/api';
import { nextActions, SubOrder } from '@/lib/suborders';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';

const LABEL: Record<string, string> = { new: 'جدید', accepted: 'پذیرفته', preparing: 'آماده‌سازی', shipped: 'ارسال شد', ready_for_pickup: 'آماده تحویل', delivered: 'تحویل شد', rejected: 'رد شد', cancelled: 'لغو شد' };
function flowOf(s: SubOrder) {
  const last = s.fulfillment_mode === 'in_person_pickup' ? 'ready_for_pickup' : 'shipped';
  const path = ['new', 'accepted', 'preparing', last, 'delivered'];
  const cur = s.status === 'pending' ? 'new' : s.status;
  if (cur === 'rejected' || cur === 'cancelled') return [{ k: cur, label: LABEL[cur], state: 'current' }];
  const idx = path.indexOf(cur);
  return path.map((k, i) => ({ k, label: LABEL[k], state: i < idx ? 'done' : i === idx ? 'current' : '' }));
}

export default function SubOrderPage() {
  const { id } = useParams<{ id: string }>();
  const { profile } = useVendor({ needApproved: true });
  const [s, setS] = useState<SubOrder | null>(null);
  const [tracking, setTracking] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const load = useCallback(() => {
    vapi<SubOrder>(`/suborders/${id}`).then((r) => { setS(r); setTracking(r.tracking_code || ''); }).catch((e) => setMsg({ t: (e as Error).message, err: true }));
  }, [id]);
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile, load]);
  async function act(status: string) {
    setBusy(true); setMsg({ t: '' });
    try {
      const r = await vapi<SubOrder>(`/suborders/${id}/status`, { method: 'POST', body: JSON.stringify({ status, tracking_code: tracking || null, note }) });
      setS(r); setNote('');
      setMsg({ t: `وضعیت به «${r.status_fa}» تغییر کرد` });
    } catch (e) { setMsg({ t: (e as Error).message, err: true }); } finally { setBusy(false); }
  }
  if (!s) return <><Msg kind="err" text={msg.t} /><Loading /></>;
  const actions = nextActions(s);
  const needsTracking = s.fulfillment_mode === 'vendor_shipping' && ['accepted', 'preparing', 'shipped'].includes(s.status);
  return (
    <div className="stack">
      <Link href="/orders" className="muted">← بازگشت به صندوق</Link>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>سفارش #{faNum(s.id)}</h1>
        <span className={`vp-pill ${s.status}`}>{s.status_fa}</span>
      </div>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      <ol className="vp-flow" aria-label="مراحل سفارش">
        {flowOf(s).map((f) => <li key={f.k} className={f.state} aria-current={f.state === 'current' ? 'step' : undefined}>{f.label}</li>)}
      </ol>
      {s.payment_status !== 'paid' && <Msg text="مشتری هنوز پرداخت نکرده است؛ پذیرش پس از پرداخت ممکن است." />}
      <div className="card stack">
        <div className="row"><b>سفارش مشتری:</b> #{faNum(s.order_id)} <b>تحویل:</b> {s.fulfillment_fa} <b>مبلغ:</b> {toman(s.subtotal_toman)}</div>
        {s.ship_to?.address && s.fulfillment_mode === 'vendor_shipping' && <div><b>نشانی ارسال:</b> {s.ship_to.address}</div>}
        <table className="table">
          <thead><tr><th>کالا</th><th>تعداد</th><th>قیمت واحد</th></tr></thead>
          <tbody>{s.items?.map((i) => <tr key={`${i.product_id}`}><td>{i.name_fa}</td><td>{faNum(i.qty)}</td><td>{toman(i.unit_price_toman)}</td></tr>)}</tbody>
        </table>
        {s.tracking_code && <div><b>کد رهگیری:</b> <span dir="ltr">{s.tracking_code}</span></div>}
      </div>
      {actions.length > 0 && (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>اقدام بعدی</h2>
          {needsTracking && (
            <div><label className="label" htmlFor="tr">کد رهگیری مرسوله (برای «ارسال شد» الزامی است)</label>
              <input id="tr" className="input" dir="ltr" value={tracking} onChange={(e) => setTracking(e.target.value)} maxLength={64} /></div>
          )}
          <div><label className="label" htmlFor="nt">یادداشت (اختیاری)</label><input id="nt" className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} /></div>
          <div className="row">{actions.map((a) => (
            <button key={a.status} className={`btn ${a.danger ? 'danger' : ''}`} disabled={busy} onClick={() => act(a.status)}>{a.label}</button>
          ))}</div>
        </div>
      )}
    </div>
  );
}
