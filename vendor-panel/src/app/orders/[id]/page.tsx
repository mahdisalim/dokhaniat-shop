'use client';
import Link from 'next/link';
import OrderStatusChip from '@/components/OrderStatusChip';
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { faNum, toman, vapi } from '@/lib/api';
import { flowOf, LIABILITY_FA, nextActions, SubOrder } from '@/lib/suborders';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Loading } from '@/components/States';
import { COMMISSION_NOTE, pct } from '@/lib/commission';

const dt = (s?: string | null) => (s ? new Date(s).toLocaleString('fa-IR', { dateStyle: 'medium', timeStyle: 'short' }) : '');

export default function SubOrderPage() {
  const { id } = useParams<{ id: string }>();
  const { profile } = useVendor({ needApproved: true });
  const [s, setS] = useState<SubOrder | null>(null);
  const [tracking, setTracking] = useState('');
  const [carrier, setCarrier] = useState('');
  const [note, setNote] = useState('');
  const [checked, setChecked] = useState(false);
  const [defect, setDefect] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ t: string; err?: boolean }>({ t: '' });
  const load = useCallback(() => {
    vapi<SubOrder>(`/suborders/${id}`).then((r) => { setS(r); setTracking(r.tracking_code || ''); setCarrier(r.carrier || ''); }).catch((e) => setMsg({ t: (e as Error).message, err: true }));
  }, [id]);
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile, load]);
  async function act(status: string) {
    if (!s) return;
    const pickupDone = s.fulfillment_mode === 'in_person_pickup' && status === 'delivered';
    if (pickupDone && !checked) { setMsg({ t: 'پیش از ثبت تحویل، بررسی کالا توسط مشتری را تأیید کنید', err: true }); return; }
    setBusy(true); setMsg({ t: '' });
    try {
      const r = await vapi<SubOrder>(`/suborders/${id}/status`, {
        method: 'POST',
        body: JSON.stringify({
          status, tracking_code: tracking || null, carrier: carrier || null, note,
          handover: pickupDone ? { checked: true, visible_defect_note: defect.trim() } : undefined,
        }),
      });
      setS(r); setNote('');
      setMsg({ t: `وضعیت به «${r.status_fa}» تغییر کرد` });
    } catch (e) { setMsg({ t: (e as Error).message, err: true }); } finally { setBusy(false); }
  }
  if (!s) return <><Msg kind="err" text={msg.t} /><Loading /></>;
  const actions = nextActions(s);
  const direct = s.fulfillment_mode === 'vendor_direct' || s.fulfillment_mode === 'vendor_shipping';
  const hasCm = s.commission_toman !== undefined || s.service_fee_toman !== undefined;
  const itemsTotal = (s.items || []).reduce((a, i) => a + i.unit_price_toman * i.qty, 0);
  const cm = Number(s.commission_toman || 0), fee = Number(s.service_fee_toman || 0);
  const pickup = s.fulfillment_mode === 'in_person_pickup';
  const fulfil = s.fulfillment_mode === 'platform_fulfilment';
  const needsTracking = direct && ['accepted', 'preparing', 'shipped'].includes(s.status);
  const pickupReady = pickup && s.status === 'ready_for_pickup';
  return (
    <div className="stack">
      <Link href="/orders" className="muted vp-back">← بازگشت به صندوق</Link>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>سفارش #{faNum(s.id)}</h1>
        <OrderStatusChip status={s.status} label={s.status_fa} />
      </div>
      <Msg kind={msg.err ? 'err' : 'ok'} text={msg.t} />
      {s.sla ? (
        <div className={`vp-sla ${s.sla.breached ? 'late' : ''}`} role="status">
          {s.sla.breached ? 'مهلت گذشته: ' : 'مهلت: '}{s.sla.label_fa} — {dt(s.sla.due_at)}
        </div>
      ) : null}
      <ol className="vp-flow" aria-label="مراحل سفارش">
        {flowOf(s).map((f) => <li key={f.k} className={f.state} aria-current={f.state === 'current' ? 'step' : undefined}>{f.label}</li>)}
      </ol>
      {s.payment_status !== 'paid' && <Msg text="مشتری هنوز پرداخت نکرده است؛ پذیرش پس از پرداخت ممکن است." />}
      {s.status_note && ['hub_rejected', 'handover_failed', 'cancelled', 'rejected'].includes(s.status) ? <Msg kind="err" text={s.status_note} /> : null}
      <div className="card stack">
        <div className="row"><b>سفارش مشتری:</b> #{faNum(s.order_id)} <b>تحویل:</b> {s.fulfillment_fa} <b>مبلغ:</b> {toman(s.subtotal_toman)}</div>
        {direct && s.delivery?.method_name_fa ? (
          <div><b>روش ارسال انتخابی مشتری:</b> {s.delivery.method_name_fa}
            {s.delivery.eta_days_max != null ? <span className="muted"> — تحویل {faNum(s.delivery.eta_days_min ?? 0)} تا {faNum(s.delivery.eta_days_max)} روز</span> : null}
            {s.delivery.weight_grams ? <span className="muted"> — وزن بسته {faNum(s.delivery.weight_grams)} گرم</span> : null}</div>
        ) : null}
        {direct && s.shipping_toman ? <div><b>هزینهٔ ارسال دریافتی:</b> {toman(s.shipping_toman)}</div> : null}
        {direct && s.ship_to?.address && <div className="stack" style={{ gap: 4 }}>
          <div><b>نشانی ارسال:</b> {s.ship_to.name ? `${s.ship_to.name} · ${s.ship_to.phone || ''}` : s.ship_to.address}</div>
          {s.ship_to.province || s.ship_to.city ? <div>{[s.ship_to.province, s.ship_to.city].filter(Boolean).join('، ')}</div> : null}
          {s.ship_to.line1 ? <div>{s.ship_to.line1}</div> : null}
          {s.ship_to.postal_code ? <div>کد پستی: <span dir="ltr">{s.ship_to.postal_code}</span></div> : null}
        </div>}
        {s.liability_leg ? <div className="muted">مسئولیت کالا در این مرحله: {LIABILITY_FA[s.liability_leg] || s.liability_leg}</div> : null}
        <div className="vp-table-wrap" role="region" aria-label="اقلام سفارش" tabIndex={0}>
          <table className="table">
            <thead><tr><th>کالا</th><th>{s.channel === 'wholesale' ? 'تعداد بستهٔ عمده' : 'تعداد'}</th>{s.channel === 'wholesale' && <th>تعداد واحد خرده</th>}<th>{s.channel === 'wholesale' ? 'قیمت هر بستهٔ عمده' : 'قیمت واحد'}</th><th>جمع</th>{hasCm ? <th>کمیسیون</th> : null}</tr></thead>
            <tbody>{s.items?.map((i) => <tr key={`${i.product_id}`}><td>{i.name_fa}</td><td>{faNum(i.qty)}</td>{s.channel === 'wholesale' && <td>{faNum(i.qty * (i.units_per_pack || 1))}</td>}<td>{toman(i.unit_price_toman)}</td><td>{toman(i.qty * i.unit_price_toman)}</td>
              {hasCm ? <td>{pct(i.commission_rate_bp || 0)} · {toman(i.commission_toman || 0)}</td> : null}</tr>)}</tbody>
          </table>
        </div>
        {hasCm ? (
          <div className="vp-commission" aria-label="خلاصهٔ مالی این سفارش">
            <div className="vp-money-lines">
              <div><span>مبلغ کالا</span><span>{toman(itemsTotal)}</span></div>
              <div><span>کمیسیون (فقط روی مبلغ کالا)</span><span>− {toman(cm)}</span></div>
              {fee > 0 ? <div><span>کارمزد ثابت خدمات ({s.fulfillment_fa})</span><span>− {toman(fee)}</span></div> : null}
              {direct && s.shipping_toman ? <div><span>هزینهٔ ارسال دریافتی</span><span>+ {toman(s.shipping_toman)}</span></div> : null}
              <div className="total"><span>سهم شما از این سفارش</span><span>{toman(itemsTotal - cm - fee + (direct ? s.shipping_toman || 0 : 0))}</span></div>
            </div>
            <div className="muted">{COMMISSION_NOTE} مبلغ پس از تحویل و پایان مهلت مرجوعی قابل تسویه می‌شود.</div>
          </div>
        ) : null}
        {s.tracking_code && <div><b>کد رهگیری:</b> <span dir="ltr">{s.tracking_code}</span>{s.carrier_fa ? ` (${s.carrier_fa})` : ''}</div>}
        {s.handover?.checked ? <div><b>تحویل حضوری:</b> بررسی توسط مشتری ثبت شد{s.handover.visible_defect_note ? ` — ایراد ظاهری: ${s.handover.visible_defect_note}` : ' — بدون ایراد ظاهری'}</div> : null}
      </div>
      {fulfil ? (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>تحویل به فروشگاه</h2>
          <p className="muted" style={{ margin: 0 }}>کالا را آماده و بسته‌بندی کنید و «آماده تحویل به مأمور فروشگاه» را بزنید. زمان مراجعهٔ مأمور به شما اعلام می‌شود؛ تا تحویل به مأمور، مسئولیت کالا با شماست.</p>
          {s.collection ? (
            <div>
              <b>جمع‌آوری:</b> {s.collection.scheduled_for ? dt(s.collection.scheduled_for) : 'زمان هنوز تعیین نشده'}
              {s.collection.courier ? ` — مأمور: ${s.collection.courier}` : ''}
              {s.collection.result && s.collection.result !== 'pending' ? ` — نتیجه: ${s.collection.result === 'collected' ? 'تحویل گرفته شد' : s.collection.result === 'failed' ? 'انجام نشد' : s.collection.result}` : ''}
              {s.collection.note ? <div className="muted">{s.collection.note}</div> : null}
            </div>
          ) : s.status === 'awaiting_collection' ? <div className="muted">در صف برنامه‌ریزی جمع‌آوری.</div> : null}
        </div>
      ) : null}
      {pickup && s.delivery?.pickup ? (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>تحویل حضوری</h2>
          <div><b>نشانی اعلام‌شده به مشتری:</b> {s.delivery.pickup.address}</div>
          {s.delivery.pickup.hours_fa ? <div><b>ساعت تحویل:</b> {s.delivery.pickup.hours_fa}</div> : null}
        </div>
      ) : null}
      {actions.length > 0 && (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>اقدام بعدی</h2>
          {needsTracking && (
            <div className="vp-form">
              <div><label className="label" htmlFor="tr">کد رهگیری مرسوله (برای «ارسال شد» الزامی است)</label>
                <input id="tr" className="input" dir="ltr" value={tracking} onChange={(e) => setTracking(e.target.value)} maxLength={64} /></div>
              <div><label className="label" htmlFor="cr">شرکت حمل یا پیک <span className="muted">(اختیاری)</span></label>
                <input id="cr" className="input" value={carrier} onChange={(e) => setCarrier(e.target.value)} maxLength={64} /></div>
            </div>
          )}
          {pickupReady && (
            <fieldset className="vp-fieldset stack" style={{ gap: 'var(--space-2)' }}>
              <legend className="label">هنگام تحویل حضوری</legend>
              <label className="vp-check"><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />مشتری کالا را بررسی کرد</label>
              <div><label className="label" htmlFor="df">ایراد ظاهری که مشتری اعلام کرد <span className="muted">(اگر بود)</span></label>
                <textarea id="df" className="input" rows={2} value={defect} onChange={(e) => setDefect(e.target.value)} maxLength={1000} aria-describedby="df-h" />
                <small id="df-h" className="muted">ایرادهای ظاهری فقط هنگام تحویل قابل ثبت‌اند؛ ایرادهای پنهان در مهلت مرجوعی بررسی می‌شوند.</small></div>
            </fieldset>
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
