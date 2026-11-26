'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { MODE_FA, SALES_FA, VENDOR_STATUS_FA, VendorProfile, vendorErr } from '@/lib/vendors';

type Offer = { id: number; price_toman: number; stock: number; reserved: number; is_active: boolean; fulfillment_modes: string[]; sale_mode: string; product: { id: number; name_fa: string; sku: string } };
type Sub = { id: number; order_id: number; status: string; status_fa: string; payment_status: string; fulfillment_mode: string; subtotal_toman: number; tracking_code: string | null; created_at: string | null; items: { name_fa: string; qty: number }[] };
type Detail = { profile: VendorProfile; documents: { id: number; kind: string; title: string; note: string }[]; product_requests: { id: number; name_fa: string; status: string }[]; offers: Offer[]; suborders: Sub[] };
const fmt = (n: number) => `${Number(n || 0).toLocaleString('fa-IR')} تومان`;

export default function AdminVendorDetail() {
  const { ready } = useRequireAdmin();
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    if (!ready) return;
    api<Detail>(`/vendor/admin/vendors/${id}`).then(setD).catch((e) => setErr(vendorErr(e)));
  }, [ready, id]);
  if (!ready) return null;
  if (!d) return <div className="stack"><Link href="/vendors" className="muted">← فروشندگان</Link>{err ? <div className="card" role="alert">{err}</div> : <p className="muted">در حال بارگذاری…</p>}</div>;
  const p = d.profile;
  return (
    <div className="stack">
      <Link href="/vendors" className="muted">← فروشندگان</Link>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>{p.shop_name_fa}</h1>
        <span className="badge">{VENDOR_STATUS_FA[p.status] || p.status}</span>
      </div>
      <div className="card stack">
        <div className="row"><b>نشانی:</b> <span dir="ltr">{p.slug}</span> <b>شناسه کاتالوگ:</b> {p.catalog_vendor_id ?? '—'} <b>کاربر:</b> #{p.user_id}</div>
        <div className="row"><b>تماس:</b> {p.contact_name} <span dir="ltr">{p.phone}</span> <span dir="ltr">{p.email}</span> <b>شهر:</b> {p.city || '—'}</div>
        <div className="row"><b>نوع فروش:</b> {SALES_FA[p.sales_mode]} <b>تحویل:</b> {p.delivery_modes.map((m) => MODE_FA[m]).join('، ')}</div>
        {p.pickup_address && <div><b>نشانی تحویل حضوری:</b> {p.pickup_address}</div>}
        {p.address && <div><b>نشانی:</b> {p.address}</div>}
        {p.admin_note && <div><b>یادداشت مدیر:</b> {p.admin_note}</div>}
        <div className="muted">ثبت: {p.created_at ? formatJalali(p.created_at) : '—'} — تأیید: {p.approved_at ? formatJalali(p.approved_at) : '—'}</div>
      </div>
      <h2 style={{ margin: 0, fontSize: '1.15rem' }}>پیشنهادها ({d.offers.length})</h2>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>کالا</th><th>قیمت</th><th>موجودی</th><th>رزرو</th><th>تحویل</th><th>وضعیت</th></tr></thead>
        <tbody>{d.offers.map((o) => (
          <tr key={o.id}><td>{o.product?.name_fa}<div className="muted" dir="ltr" style={{ fontSize: 12 }}>{o.product?.sku}</div></td><td>{fmt(o.price_toman)}</td><td>{o.stock}</td><td>{o.reserved}</td>
            <td>{o.fulfillment_modes.map((m) => MODE_FA[m]).join('، ')}</td><td>{o.is_active ? 'فعال' : 'غیرفعال'}</td></tr>))}
          {d.offers.length === 0 && <tr><td colSpan={6} className="muted">پیشنهادی نیست</td></tr>}</tbody>
      </table></div>
      <h2 style={{ margin: 0, fontSize: '1.15rem' }}>زیرسفارش‌ها ({d.suborders.length})</h2>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>زیرسفارش</th><th>سفارش</th><th>اقلام</th><th>مبلغ</th><th>تحویل</th><th>پرداخت</th><th>وضعیت</th><th>رهگیری</th></tr></thead>
        <tbody>{d.suborders.map((s) => (
          <tr key={s.id}><td>#{s.id}</td><td><Link href={`/orders/${s.order_id}`} style={{ textDecoration: 'underline' }}>#{s.order_id}</Link></td>
            <td>{s.items.map((i) => `${i.name_fa} × ${i.qty}`).join('، ')}</td><td>{fmt(s.subtotal_toman)}</td><td>{MODE_FA[s.fulfillment_mode]}</td>
            <td>{s.payment_status === 'paid' ? 'پرداخت‌شده' : 'در انتظار'}</td><td>{s.status_fa}</td><td dir="ltr">{s.tracking_code || '—'}</td></tr>))}
          {d.suborders.length === 0 && <tr><td colSpan={8} className="muted">زیرسفارشی نیست</td></tr>}</tbody>
      </table></div>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <div className="card stack" style={{ flex: 1, minWidth: 260 }}><b>مدارک (ثبت‌شده، بدون فایل)</b>
          {d.documents.length ? d.documents.map((x) => <div key={x.id}>{x.kind}: {x.title} <span className="muted">{x.note}</span></div>) : <span className="muted">—</span>}</div>
        <div className="card stack" style={{ flex: 1, minWidth: 260 }}><b>درخواست‌های کالا</b>
          {d.product_requests.length ? d.product_requests.map((x) => <div key={x.id}>{x.name_fa} — {x.status}</div>) : <span className="muted">—</span>}
          <Link href="/vendor-requests" className="btn sm secondary">بررسی درخواست‌ها</Link></div>
      </div>
    </div>
  );
}
