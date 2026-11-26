'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { Skeleton } from '@/components/ui/Skeleton';
import { MODE_FA, SALES_FA, VENDOR_STATUS_FA, VENDOR_STATUS_ORDER, VendorProfile, vendorErr } from '@/lib/vendors';

/** Vendor list: filter by onboarding status; every decision happens on the review page. */
export default function AdminVendorsPage() {
  const { ready } = useRequireAdmin();
  const [rows, setRows] = useState<VendorProfile[]>([]);
  const [filter, setFilter] = useState('submitted');
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!ready) return;
    setErr(''); setLoading(true);
    api<VendorProfile[]>(`/vendor/admin/vendors${filter ? `?status=${filter}` : ''}`)
      .then(setRows).catch((e) => { setErr(vendorErr(e)); setRows([]); }).finally(() => setLoading(false));
  }, [ready, filter]);

  if (!ready) return null;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>فروشندگان</h1>
        <Link className="btn secondary sm" href="/vendor-requests">درخواست‌های کالای جدید</Link>
      </div>
      <div className="row rv-filters" role="group" aria-label="فیلتر وضعیت">
        {[...VENDOR_STATUS_ORDER, ''].map((s) => (
          <button key={s || 'all'} type="button" className={`chip ${filter === s ? 'active' : ''}`} aria-pressed={filter === s} onClick={() => setFilter(s)}>{s ? VENDOR_STATUS_FA[s] : 'همه'}</button>
        ))}
      </div>
      {err && <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>}
      <div className="table-wrap">
        <table className="table rv-table">
          <thead><tr><th>فروشگاه</th><th>تماس</th><th>نوع فروش</th><th>تحویل</th><th>وضعیت</th><th>سفارش باز</th><th>ارسال / ثبت</th><th><span className="sr-only">عملیات</span></th></tr></thead>
          <tbody>
            {rows.map((v) => (
              <tr key={v.id}>
                <td data-label="فروشگاه"><Link href={`/vendors/${v.id}`} style={{ textDecoration: 'underline' }}>{v.shop_name_fa}</Link><div className="muted" dir="ltr" style={{ fontSize: 12 }}>{v.slug}</div></td>
                <td data-label="تماس">{v.contact_name || '—'}<div className="muted" dir="ltr" style={{ fontSize: 12 }}>{v.phone} {v.email}</div></td>
                <td data-label="نوع فروش">{SALES_FA[v.sales_mode] || v.sales_mode}</td>
                <td data-label="تحویل">{v.delivery_modes.map((m) => MODE_FA[m] || m).join('، ')}</td>
                <td data-label="وضعیت"><span className={`rv-pill ${v.status}`}>{VENDOR_STATUS_FA[v.status] || v.status}</span>
                  {v.selling_blocked_reason && <div className="rv-pill rejected" style={{ marginTop: 4 }}>فروش متوقف</div>}
                  {(v.review_round || 0) > 1 && <div className="muted" style={{ fontSize: 12 }}>دور {(v.review_round || 0).toLocaleString('fa-IR')}</div>}</td>
                <td data-label="سفارش باز">{(v.open_suborders ?? 0).toLocaleString('fa-IR')}</td>
                <td data-label="ارسال / ثبت">{v.submitted_at ? formatJalali(v.submitted_at) : v.created_at ? formatJalali(v.created_at) : '—'}</td>
                <td><Link className={`btn sm ${v.status === 'submitted' ? '' : 'secondary'}`} href={`/vendors/${v.id}`}>{v.status === 'submitted' ? 'بررسی' : 'جزئیات'}</Link></td>
              </tr>
            ))}
            {loading && Array.from({ length: 3 }).map((_, i) => <tr key={`s${i}`}><td colSpan={8}><Skeleton style={{ height: 28 }} /></td></tr>)}
            {!loading && rows.length === 0 && !err && <tr><td colSpan={8} className="muted" style={{ textAlign: 'center', padding: 24 }}>{filter ? `فروشنده‌ای در وضعیت «${VENDOR_STATUS_FA[filter]}» نیست.` : 'هنوز درخواست فروشندگی ثبت نشده است.'}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
