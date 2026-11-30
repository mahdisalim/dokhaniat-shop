'use client';
import StatusChip from './StatusChip';
import { customerStatus } from '@/lib/order-status';
import { formatJalali, formatToman } from '@/lib/i18n';
import { MODE_FA, etaText, timelineState, type OrderDelivery } from '@/lib/delivery';

/** Phase 2b: one block per seller parcel — mode, steps, tracking (one link per parcel), ETA and the seller terms. */
export default function OrderFulfilment({ data, items }: {
  data: OrderDelivery; items: { name_fa: string; qty: number; vendor_order_id?: number | null; product_id: number }[];
}) {
  if (!data.suborders.length) return null;
  const parcels = new Set<number>();
  return (
    <section className="card stack" aria-labelledby="fl-title">
      <h2 id="fl-title" className="account-section-title">ارسال و تحویل{data.suborders.length > 1 ? ' (به تفکیک فروشنده)' : ''}</h2>
      {data.suborders.map((v) => {
        const states = timelineState(v.timeline || [], v.status);
        const sh = v.shipment;
        const showShip = sh && !parcels.has(sh.id);
        if (sh) parcels.add(sh.id);
        const code = sh?.tracking_code || v.tracking_code;
        const url = sh?.tracking_url || v.tracking_url;
        const carrier = sh?.carrier_fa || v.carrier_fa;
        const d = v.delivery || {};
        const eta = etaText(v.eta_days_min, v.eta_days_max);
        const lines = items.filter((i) => i.vendor_order_id === v.id);
        return (
          <div key={v.id} className="ret-card">
            <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
              <strong>{v.vendor_name_fa || 'فروشنده'}</strong>
              <StatusChip status={customerStatus(v.status, v.status_fa)} />
            </div>
            <div className="muted">{v.fulfillment_mode_fa || MODE_FA[v.fulfillment_mode] || v.fulfillment_mode}{v.shipping_method?.name_fa ? `: ${v.shipping_method.name_fa}` : ''}{eta && v.status !== 'delivered' ? ` — ${eta}` : ''}</div>
            {lines.length ? <div className="muted" style={{ fontSize: 13 }}>{lines.map((i) => `${i.name_fa} × ${i.qty.toLocaleString('fa-IR')}`).join('، ')}</div> : null}
            {v.timeline?.length ? (
              <ol className="fl-steps" aria-label={`مراحل ارسال ${v.vendor_name_fa || ''}`}>
                {v.timeline.map((t, i) => (
                  <li key={t.status} className={states[i]} aria-current={states[i] === 'current' ? 'step' : undefined}>
                    <span className="fl-dot" aria-hidden="true" />{customerStatus(t.status, t.label_fa).customer}
                  </li>
                ))}
              </ol>
            ) : null}
            {v.status_note && ['hub_rejected', 'handover_failed', 'cancelled', 'rejected'].includes(v.status) ? <div role="status">{v.status_note}</div> : null}
            {code && (showShip || !sh) ? (
              <div>
                <span className="muted">کد رهگیری{carrier ? ` (${carrier})` : ''}:</span> <strong dir="ltr">{code}</strong>
                {url ? <> — <a href={url} target="_blank" rel="noopener noreferrer" className="dlv-link">پیگیری مرسوله</a></> : null}
              </div>
            ) : sh && !showShip ? <div className="muted" style={{ fontSize: 13 }}>همراه بستهٔ بالا ارسال می‌شود.</div> : null}
            {v.fulfillment_mode === 'in_person_pickup' && d.pickup ? (
              <div className="stack" style={{ gap: 2 }}>
                <div><span className="muted">محل تحویل:</span> {d.pickup.address}</div>
                {d.pickup.hours_fa ? <div><span className="muted">ساعت تحویل:</span> {d.pickup.hours_fa}</div> : null}
                {d.pickup.map_url ? <a href={d.pickup.map_url} target="_blank" rel="noopener noreferrer" className="dlv-link">مشاهده روی نقشه</a> : null}
                {v.status !== 'delivered' ? <div className="muted" style={{ fontSize: 13 }}>هنگام تحویل کالا را بررسی کنید؛ ایرادهای ظاهری همان لحظه ثبت می‌شوند.</div> : null}
              </div>
            ) : null}
            {v.handover?.visible_defect_note ? <div><span className="muted">ایراد ثبت‌شده هنگام تحویل:</span> {v.handover.visible_defect_note}</div> : null}
            {v.delivered_at ? <div className="muted" style={{ fontSize: 13 }}>تحویل: {formatJalali(v.delivered_at)}</div> : null}
            {(d.description_fa || d.terms_fa) ? (
              <details className="dlv-more">
                <summary>شرایط ارسال فروشنده</summary>
                {d.description_fa ? <p className="dlv-text">{d.description_fa}</p> : null}
                {d.terms_fa ? <p className="dlv-text">{d.terms_fa}</p> : null}
              </details>
            ) : null}
            {v.shipping_toman ? <div className="muted" style={{ fontSize: 13 }}>هزینهٔ ارسال این بخش: {formatToman(v.shipping_toman)} تومان</div> : null}
          </div>
        );
      })}
    </section>
  );
}
