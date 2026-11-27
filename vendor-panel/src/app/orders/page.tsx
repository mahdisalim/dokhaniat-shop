'use client';
import Link from 'next/link';
import { Suspense, useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { faNum, toman, vapi } from '@/lib/api';
import { SubOrder } from '@/lib/suborders';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';

const FILTERS = [['', 'همه'], ['open', 'باز'], ['new', 'جدید'], ['accepted', 'پذیرفته'], ['preparing', 'آماده‌سازی'], ['shipped', 'ارسال‌شده'], ['ready_for_pickup', 'آماده تحویل'], ['awaiting_collection', 'در انتظار مأمور فروشگاه'], ['delivered', 'تحویل‌شده'], ['rejected', 'ردشده'], ['cancelled', 'لغوشده']];

function Inbox() {
  const { profile } = useVendor({ needApproved: true });
  const sp = useSearchParams();
  const [status, setStatus] = useState(sp.get('status') || '');
  const [rows, setRows] = useState<SubOrder[] | null>(null);
  const [err, setErr] = useState('');
  const load = useCallback(() => {
    vapi<SubOrder[]>(`/suborders${status ? `?status=${status}` : ''}`).then(setRows).catch((e) => setErr((e as Error).message));
  }, [status]);
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile, load]);
  async function resync() {
    try { await vapi('/suborders/resync', { method: 'POST' }); load(); } catch (e) { setErr((e as Error).message); }
  }
  if (!profile) return <Loading />;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>صندوق سفارش‌ها</h1>
        <button className="btn secondary sm" onClick={resync}>به‌روزرسانی از سرور</button>
      </div>
      <div className="row" role="group" aria-label="فیلتر وضعیت">{FILTERS.map(([v, l]) => <button key={v} className={`chip ${status === v ? 'active' : ''}`} aria-pressed={status === v} onClick={() => setStatus(v)}>{l}</button>)}</div>
      <Msg kind="err" text={err} />
      <div className="card vp-table-wrap">
        {rows === null ? <Loading /> : rows.length === 0 ? <Empty title={status ? 'سفارشی در این وضعیت نیست' : 'هنوز سفارشی ندارید'} body="سفارش‌ها پس از ثبت مشتری اینجا می‌آیند و با پرداخت، قابل پذیرش می‌شوند." href={status ? undefined : '/offers'} cta={status ? undefined : 'افزودن پیشنهاد'} /> : (
          <table className="table vp-rtable">
            <thead><tr><th>شماره</th><th>سفارش مشتری</th><th>اقلام</th><th>مبلغ</th><th>تحویل</th><th>پرداخت</th><th>وضعیت</th></tr></thead>
            <tbody>{rows.map((s) => (
              <tr key={s.id}>
                <td data-label="شماره"><Link href={`/orders/${s.id}`} style={{ textDecoration: 'underline' }}>#{faNum(s.id)}</Link></td>
                <td data-label="سفارش مشتری">#{faNum(s.order_id)}</td>
                <td data-label="اقلام">{faNum(s.items?.reduce((a, i) => a + i.qty, 0))}</td>
                <td data-label="مبلغ">{toman(s.subtotal_toman)}</td>
                <td data-label="تحویل">{s.fulfillment_fa}</td>
                <td data-label="پرداخت">{s.payment_status === 'paid' ? <span className="vp-pill approved">پرداخت‌شده</span> : <span className="vp-pill">در انتظار پرداخت</span>}</td>
                <td data-label="وضعیت"><span className={`vp-pill ${s.status}`}>{s.status_fa}</span>{s.sla?.breached ? <span className="vp-sla late" style={{ marginInlineStart: 6 }}>دیرکرد</span> : null}</td>
              </tr>))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default function OrdersPage() {
  return <Suspense fallback={<Loading />}><Inbox /></Suspense>;
}
