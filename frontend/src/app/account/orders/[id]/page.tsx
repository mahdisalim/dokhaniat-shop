'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali, formatToman, t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { ORDER_STATUS_FA, ORDER_STEPPER, normalizeOrderStatus, openInvoice, orderStatusTone, statusLabel } from '@/lib/account';
import Sku from '@/components/ui/Sku';
import OrderFulfilment from '@/components/account/OrderFulfilment';
import OrderReturns from '@/components/account/OrderReturns';
import PayAgain from '@/components/account/PayAgain';
import { MODE_FA, type Eligibility, type OrderDelivery, type ReturnRequest } from '@/lib/delivery';

type Item = { product_id: number; sku: string; name_fa: string; qty: number; unit_price_toman: number; vendor_order_id?: number | null };
type SubOrder = { id: number; vendor_id: number; vendor_name_fa?: string; status: string; status_fa?: string; fulfillment_mode: string; tracking_code?: string | null };
// Sub-orders of the platform vendor follow the parent order's lifecycle (admin); others have their own.
const PLATFORM_VENDOR_ID = Number(process.env.NEXT_PUBLIC_PLATFORM_VENDOR_ID || 1);
type Order = {
  id: number; status: string; total_toman: number; tracking_code?: string | null;
  warranty_note: string; shipping_address: string; shipping_method?: string;
  created_at: string; paid_at?: string | null; payment_expires_at?: string | null; items: Item[];
  discount_toman?: number; subtotal_toman?: number | null; shipping_toman?: number; shipping_label_fa?: string;
  vat_percent?: number; vat_toman?: number; buyer_type?: string; vendor_orders?: SubOrder[];
};
type Hist = { id: number; from_status: string; to_status: string; note?: string; created_at?: string | null };

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const toast = useToast();
  const [order, setOrder] = useState<Order | null>(null);
  const [hist, setHist] = useState<Hist[]>([]);
  const [err, setErr] = useState('');
  const [dlv, setDlv] = useState<OrderDelivery | null>(null);
  const [elig, setElig] = useState<Eligibility | null>(null);
  const [rets, setRets] = useState<ReturnRequest[]>([]);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const id = params.id;
    if (!id) return;
    api<Order>(`/orders/orders/${id}`).then(setOrder).catch((e) => setErr(String(e.message || e)));
    api<Hist[]>(`/orders/orders/${id}/history`).then(setHist).catch(() => setHist([]));
    api<OrderDelivery>(`/orders/orders/${id}/delivery`).then(setDlv).catch(() => setDlv(null));
  }, [params.id]);

  useEffect(() => {
    const id = params.id;
    if (!id) return;
    api<Eligibility>(`/orders/orders/${id}/return-eligibility`).then(setElig).catch(() => setElig(null));
    api<ReturnRequest[]>(`/orders/orders/${id}/returns`).then(setRets).catch(() => setRets([]));
  }, [params.id, tick]);

  async function printInvoice() {
    if (!order) return;
    try { await openInvoice(order.id); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  if (err) return <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>;
  if (!order) return <div className="card skeleton" style={{ height: 240 }} />;

  const current = normalizeOrderStatus(order.status);
  const offPath = current === 'rejected' || current === 'cancelled';
  const offNote = hist.find((h) => normalizeOrderStatus(h.to_status) === current && h.note)?.note;

  return (
    <div className="stack fade-up">
      <p className="muted" style={{ margin: 0 }}><Link href="/account/orders">سفارش‌ها</Link> / #{order.id}</p>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <h1 style={{ margin: 0 }}>سفارش #{order.id}</h1>
        <span className={`badge ${orderStatusTone(order.status)}`}>{statusLabel(ORDER_STATUS_FA, order.status)}</span>
      </div>
      <PayAgain order={order} />
      <ol className="order-stepper" aria-label="مراحل سفارش">
        {ORDER_STEPPER.map((s, i) => {
          const idx = (ORDER_STEPPER as readonly string[]).indexOf(current);
          const state = offPath ? 'idle' : idx < 0 ? 'idle' : i < idx ? 'done' : i === idx ? 'current' : 'idle';
          return (
            <li key={s} className={state}>
              <span className="order-step-dot" />
              <span>{statusLabel(ORDER_STATUS_FA, s)}</span>
            </li>
          );
        })}
      </ol>
      {offPath ? (
        <div className="card" role="status">{statusLabel(ORDER_STATUS_FA, current)}{offNote ? ` — ${offNote}` : ''}</div>
      ) : null}
      <section className="card stack">
        <div><span className="muted">تاریخ:</span> {formatJalali(order.created_at)}</div>
        <div><span className="muted">{t.account.tracking}:</span> {order.tracking_code ? <strong>{order.tracking_code}</strong> : 'پس از ارسال اعلام می‌شود'}</div>
        {order.warranty_note ? <div><span className="muted">{t.account.warranty}:</span> {order.warranty_note}</div> : null}
        <div><span className="muted">روش ارسال:</span> {order.shipping_label_fa || (order.shipping_method && order.shipping_method !== 'standard' && order.shipping_method !== 'express' ? order.shipping_method : 'ارسال توسط فروشگاه')}</div>
        <div><span className="muted">آدرس:</span> {order.shipping_address || '—'}</div>
        {order.buyer_type === 'company' ? <div><span className="muted">فاکتور:</span> رسمی (حقوقی)</div> : null}
        <dl className="order-sum">
          <dt>جمع اقلام</dt><dd>{formatToman(order.subtotal_toman ?? order.items.reduce((a, i) => a + i.unit_price_toman * i.qty, 0))} {t.shop.toman}</dd>
          {order.discount_toman ? <><dt>تخفیف</dt><dd>− {formatToman(order.discount_toman)} {t.shop.toman}</dd></> : null}
          {order.shipping_toman || order.shipping_label_fa ? <><dt>هزینه ارسال</dt><dd>{order.shipping_toman ? `${formatToman(order.shipping_toman)} ${t.shop.toman}` : 'رایگان'}</dd></> : null}
          {order.vat_toman ? <><dt>مالیات بر ارزش افزوده ({(order.vat_percent || 0).toLocaleString('fa-IR')}٪)</dt><dd>{formatToman(order.vat_toman)} {t.shop.toman}</dd></> : null}
        </dl>
        <div className="price">{formatToman(order.total_toman)} {t.shop.toman}</div>
        <div className="row">
          <button type="button" className="btn secondary sm" onClick={printInvoice}>مشاهده فاکتور</button>
        </div>
      </section>
      {dlv && dlv.suborders.length ? <OrderFulfilment data={dlv} items={order.items} /> : (
      (order.vendor_orders || []).some((v) => v.vendor_id !== PLATFORM_VENDOR_ID) ? (
      <section className="card stack">
        <h2 className="account-section-title">مرسوله‌ها (به تفکیک فروشنده)</h2>
        {(order.vendor_orders || []).map((v) => {
          const own = v.vendor_id !== PLATFORM_VENDOR_ID;
          return (
            <div key={v.id} className="stack" style={{ gap: 6, borderTop: '1px solid var(--color-border)', paddingTop: 10 }}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <strong>{v.vendor_name_fa || 'فروشنده'}</strong>
                <span className="badge">{own ? (v.status_fa || v.status) : statusLabel(ORDER_STATUS_FA, current)}</span>
              </div>
              <div className="muted">{MODE_FA[v.fulfillment_mode] || v.fulfillment_mode}{own && v.tracking_code ? <> — کد رهگیری: <strong dir="ltr">{v.tracking_code}</strong></> : null}</div>
              <ul style={{ margin: 0 }}>
                {order.items.filter((i) => i.vendor_order_id === v.id).map((i, idx) => (
                  <li key={idx}><Link href={`/product/${i.product_id}`}>{i.name_fa}</Link> × {i.qty} — {formatToman(i.unit_price_toman * i.qty)} {t.shop.toman}</li>
                ))}
              </ul>
            </div>
          );
        })}
      </section>
      ) : null)}
      {current === 'delivered' || rets.length || (elig?.suborders || []).some((x) => x.eligible) ? (
        <OrderReturns orderId={order.id} elig={elig} returns={rets} onChange={() => setTick((n) => n + 1)} />
      ) : null}
      <section className="card stack">
        <h2 className="account-section-title">اقلام</h2>
        <ul style={{ margin: 0 }}>
          {order.items.map((i, idx) => (
            <li key={idx}>
              <Link href={`/product/${i.product_id}`}>{i.name_fa}</Link>
              {' '}× {i.qty} — {formatToman(i.unit_price_toman * i.qty)} {t.shop.toman}
              <div className="muted"><Sku code={i.sku} /></div>
            </li>
          ))}
        </ul>
      </section>
      <section className="card stack">
        <h2 className="account-section-title">تاریخچه وضعیت</h2>
        {!hist.length && <p className="muted" style={{ margin: 0 }}>هنوز تغییری ثبت نشده است.</p>}
        <ol className="account-timeline">
          {hist.map((h) => (
            <li key={h.id}>
              <strong>{statusLabel(ORDER_STATUS_FA, h.to_status)}</strong>
              {h.from_status ? <span className="muted"> از {statusLabel(ORDER_STATUS_FA, h.from_status)}</span> : null}
              {h.created_at ? <div className="muted">{formatJalali(h.created_at)}</div> : null}
              {h.note ? <div>{h.note}</div> : null}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
