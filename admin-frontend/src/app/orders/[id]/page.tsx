'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { api, authFetch, loadAuth } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { ORDER_STATUS_FA, ORDER_STEPPER, statusFa } from '@/lib/status';
import type { AdminUser } from '@/components/admin/UserPicker';

type Item = { product_id: number; sku: string; name_fa: string; qty: number; unit_price_toman: number };
type Order = {
  id: number; status: string; total_toman: number; tracking_code?: string | null;
  warranty_note?: string; shipping_address?: string; shipping_method?: string; address_id?: number | null;
  ship_name?: string | null; ship_phone?: string | null; ship_province?: string | null; ship_city?: string | null;
  ship_line1?: string | null; ship_postal_code?: string | null;
  created_at: string; paid_at?: string | null; user_id: number; items: Item[];
  discount_toman?: number; subtotal_toman?: number | null; shipping_toman?: number; shipping_label_fa?: string;
  vat_percent?: number; vat_toman?: number; buyer_type?: string; buyer_json?: string;
};
type Hist = { id: number; from_status: string; to_status: string; note?: string; actor_name?: string; created_at?: string | null };
type Action = { to: string; label: string; needs_reason: boolean; needs_tracking: boolean };
type Life = { status: string; status_label: string; stepper: string[]; actions: Action[]; paid: boolean };

export default function AdminOrderDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [order, setOrder] = useState<Order | null>(null);
  const [life, setLife] = useState<Life | null>(null);
  const [hist, setHist] = useState<Hist[]>([]);
  const [customer, setCustomer] = useState<AdminUser | null>(null);
  const [tracking, setTracking] = useState('');
  const [invoiceHtml, setInvoiceHtml] = useState('');
  const [pending, setPending] = useState<Action | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  async function load() {
    const o = await api<Order>(`/orders/orders/${id}`);
    setOrder(o);
    setTracking(o.tracking_code || '');
    api<Hist[]>(`/orders/admin/orders/${id}/history`).then(setHist).catch(() => setHist([]));
    api<Life>(`/orders/admin/orders/${id}/lifecycle`).then(setLife).catch(() => setLife(null));
    if (o.user_id) {
      api<AdminUser>(`/auth/users/${o.user_id}?realm=customer`).then(setCustomer).catch(() => setCustomer(null));
    }
  }

  useEffect(() => { if (ready && id) load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready, id]); // eslint-disable-line

  function ask(action: Action) {
    setNote('');
    setPending(action);
  }

  async function confirmAction() {
    if (!order || !pending) return;
    if (pending.needs_reason && !note.trim()) {
      toast.push('ثبت دلیل الزامی است', 'danger');
      return;
    }
    if (pending.needs_tracking && !tracking.trim()) {
      toast.push('برای ارسال سفارش، کد پیگیری را وارد کنید', 'danger');
      return;
    }
    setBusy(true);
    try {
      const actor_name = loadAuth()?.full_name || 'ادمین';
      await api(`/orders/admin/orders/${order.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          status: pending.to,
          tracking_code: tracking,
          note: note.trim(),
          actor_name,
        }),
      });
      toast.push('وضعیت به‌روز شد', 'ok');
      setPending(null);
      await load();
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function saveTracking(e: React.FormEvent) {
    e.preventDefault();
    if (!order) return;
    try {
      await api(`/orders/admin/orders/${order.id}`, { method: 'PATCH', body: JSON.stringify({ tracking_code: tracking }) });
      toast.push('کد پیگیری ذخیره شد', 'ok');
      await load();
    } catch (err: any) {
      toast.push(String(err.message || err), 'danger');
    }
  }

  async function openInvoice() {
    const res = await authFetch(`/orders/admin/orders/${id}/invoice.html`);
    setInvoiceHtml(await res.text());
  }

  if (!ready) return <p className="muted">…</p>;
  if (!order) return <div className="card skeleton" style={{ height: 220 }} />;

  const current = life?.status || order.status;
  const actions = life?.actions || [];

  return (
    <div className="stack fade-up">
      <p className="muted" style={{ margin: 0 }}><Link href="/orders">سفارش‌ها</Link> / #{order.id}</p>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h1 style={{ margin: 0 }}>سفارش #{order.id}</h1>
        <div className="row" style={{ gap: 8 }}>
          <span className="badge">{statusFa(ORDER_STATUS_FA, current)}</span>
          {order.paid_at ? <span className="badge ok">پرداخت‌شده</span> : <span className="badge muted">پرداخت نشده</span>}
        </div>
      </div>

      <ol className="order-stepper" aria-label="مراحل سفارش">
        {ORDER_STEPPER.map((s, i) => {
          const idx = ORDER_STEPPER.indexOf(current as typeof ORDER_STEPPER[number]);
          const state = idx < 0 ? 'idle' : i < idx ? 'done' : i === idx ? 'current' : 'idle';
          return (
            <li key={s} className={state}>
              <span className="order-step-dot" />
              <span>{statusFa(ORDER_STATUS_FA, s)}</span>
            </li>
          );
        })}
      </ol>

      {actions.length > 0 && (
        <section className="card stack">
          <h2 style={{ margin: 0, fontSize: '1.05rem' }}>اقدام بعدی</h2>
          <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
            {actions.map((a) => (
              <button
                key={a.to}
                type="button"
                className={`btn sm ${a.to === 'rejected' || a.to === 'cancelled' ? 'danger' : ''}`}
                onClick={() => ask(a)}
              >
                {a.label}
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>مشتری</h2>
        {customer ? (
          <div>
            <div><strong>{customer.full_name || 'بدون نام'}</strong> <span className="muted">#{customer.id}</span></div>
            {customer.email ? <div dir="ltr">{customer.email}</div> : null}
            {customer.phone ? <div dir="ltr">{customer.phone}</div> : null}
          </div>
        ) : <p className="muted" style={{ margin: 0 }}>کاربر #{order.user_id}</p>}
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>ارسال و پیگیری</h2>
        {order.address_id ? <>
          <div><span className="muted">تحویل‌گیرنده:</span> {order.ship_name || '—'}</div>
          <div><span className="muted">موبایل:</span> <span dir="ltr">{order.ship_phone || '—'}</span></div>
          <div><span className="muted">استان و شهر:</span> {[order.ship_province, order.ship_city].filter(Boolean).join('، ') || '—'}</div>
          <div><span className="muted">نشانی:</span> {order.ship_line1 || '—'}</div>
          <div><span className="muted">کد پستی:</span> <span dir="ltr">{order.ship_postal_code || '—'}</span></div>
        </> : <div><span className="muted">آدرس ارسال قدیمی:</span> {order.shipping_address || '—'}</div>}
        <div><span className="muted">روش ارسال:</span> {order.shipping_method || '—'}</div>
        <div><span className="muted">تاریخ:</span> {formatJalali(order.created_at)}</div>
        {order.warranty_note ? <div><span className="muted">گارانتی:</span> {order.warranty_note}</div> : null}
        <form className="row" style={{ gap: 8, flexWrap: 'wrap' }} onSubmit={saveTracking}>
          <label className="label" htmlFor="trk" style={{ margin: 0 }}>کد پیگیری</label>
          <input id="trk" className="input" style={{ width: 220 }} value={tracking} onChange={(e) => setTracking(e.target.value)} />
          <button className="btn sm" type="submit">ذخیره پیگیری</button>
        </form>
        <dl className="consult-detail">
          <dt>جمع اقلام</dt><dd>{formatToman(order.subtotal_toman ?? (order.items || []).reduce((a, i) => a + i.unit_price_toman * i.qty, 0))} تومان</dd>
          {order.discount_toman ? <><dt>تخفیف</dt><dd>−{formatToman(order.discount_toman)} تومان</dd></> : null}
          {order.shipping_toman || order.shipping_label_fa ? <><dt>هزینه ارسال{order.shipping_label_fa ? ` (${order.shipping_label_fa})` : ''}</dt><dd>{formatToman(order.shipping_toman || 0)} تومان</dd></> : null}
          {order.vat_toman ? <><dt>مالیات ({(order.vat_percent || 0).toLocaleString('fa-IR')}٪)</dt><dd>{formatToman(order.vat_toman)} تومان</dd></> : null}
        </dl>
        <div className="price">{formatToman(order.total_toman)} تومان</div>
        <button type="button" className="btn sm secondary" onClick={openInvoice}>نمایش فاکتور</button>
      </section>

      {order.buyer_type === 'company' && order.buyer_json ? (() => {
        let b: Record<string, string> = {};
        try { b = JSON.parse(order.buyer_json || '{}'); } catch { b = {}; }
        const rows: [string, string][] = [['نام شرکت', b.company_name], ['شناسه ملی', b.national_id], ['کد اقتصادی', b.economic_code], ['شماره ثبت', b.registration_no], ['کد پستی', b.postal_code], ['نشانی', b.address]].filter(([, v]) => !!v) as [string, string][];
        return (
          <section className="card stack">
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>فاکتور رسمی — خریدار حقوقی</h2>
            <dl className="consult-detail">{rows.map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd dir={/^\d+$/.test(v) ? 'ltr' : undefined}>{v}</dd></div>)}</dl>
          </section>
        );
      })() : null}

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>اقلام</h2>
        <ul style={{ margin: 0 }}>
          {(order.items || []).map((i, idx) => (
            <li key={idx}>{i.name_fa} × {i.qty} — {formatToman(i.unit_price_toman * i.qty)} تومان <span className="muted">{i.sku}</span></li>
          ))}
        </ul>
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0, fontSize: '1.05rem' }}>تاریخچه وضعیت</h2>
        {!hist.length && <p className="muted" style={{ margin: 0 }}>هنوز تغییری ثبت نشده است.</p>}
        <ol className="order-timeline">
          {hist.map((h) => (
            <li key={h.id}>
              <strong>{statusFa(ORDER_STATUS_FA, h.to_status)}</strong>
              {h.from_status ? <span className="muted"> از {statusFa(ORDER_STATUS_FA, h.from_status)}</span> : null}
              {h.actor_name ? <span className="muted"> — {h.actor_name}</span> : null}
              {h.created_at ? <div className="muted">{formatJalali(h.created_at)}</div> : null}
              {h.note ? <div>{h.note}</div> : null}
            </li>
          ))}
        </ol>
      </section>

      {invoiceHtml ? (
        <iframe title="invoice" srcDoc={invoiceHtml} style={{ width: '100%', minHeight: 420, border: '1px solid var(--color-border)', borderRadius: 8 }} />
      ) : null}

      {pending && (
        <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="lc-title">
          <div className="card stack confirm-card">
            <h2 id="lc-title" style={{ margin: 0, fontSize: 18 }}>تأیید «{pending.label}»</h2>
            <p className="muted" style={{ margin: 0 }}>
              وضعیت سفارش به «{statusFa(ORDER_STATUS_FA, pending.to)}» تغییر می‌کند.
            </p>
            {pending.needs_tracking && (
              <div>
                <label className="label" htmlFor="lc-trk">کد پیگیری</label>
                <input id="lc-trk" className="input" value={tracking} onChange={(e) => setTracking(e.target.value)} autoFocus />
              </div>
            )}
            {pending.needs_reason && (
              <div>
                <label className="label" htmlFor="lc-note">دلیل (الزامی)</label>
                <textarea id="lc-note" className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} autoFocus />
              </div>
            )}
            {!pending.needs_reason && !pending.needs_tracking && (
              <div>
                <label className="label" htmlFor="lc-note">یادداشت (اختیاری)</label>
                <textarea id="lc-note" className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
              </div>
            )}
            <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="btn secondary sm" onClick={() => setPending(null)} disabled={busy}>انصراف</button>
              <button type="button" className={`btn sm ${pending.to === 'rejected' || pending.to === 'cancelled' ? 'danger' : ''}`} onClick={confirmAction} disabled={busy}>
                {busy ? '…' : 'تأیید'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
