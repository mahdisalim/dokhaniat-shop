'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import ActionDialog from '@/components/admin/ActionDialog';
import { Skeleton } from '@/components/ui/Skeleton';
import { MODE_FA, SALES_FA, VENDOR_STATUS_FA, VendorProfile, vendorErr } from '@/lib/vendors';

type Action = 'approve' | 'suspend' | 'reactivate' | 'reject';
const ACTIONS: Record<Action, { title: string; body: string; label: string; danger?: boolean; note?: 'required' | 'optional' }> = {
  approve: { title: 'تأیید فروشنده', body: 'فروشگاه در کاتالوگ فعال می‌شود و نقش «فروشنده» به حساب کاربر داده می‌شود.', label: 'تأیید', note: 'optional' },
  reject: { title: 'رد درخواست', body: 'فروشنده دلیل را در پنل می‌بیند و می‌تواند اصلاح و دوباره ارسال کند.', label: 'رد درخواست', danger: true, note: 'required' },
  suspend: { title: 'تعلیق فروشنده', body: 'پیشنهادهای این فروشنده از فروشگاه برداشته می‌شود و دسترسی پنل محدود می‌شود. سفارش‌های باز باقی می‌مانند.', label: 'تعلیق', danger: true, note: 'required' },
  reactivate: { title: 'فعال‌سازی مجدد', body: 'فروشگاه و پیشنهادهای فعال دوباره در فروشگاه نمایش داده می‌شوند.', label: 'فعال‌سازی' },
};

export default function AdminVendorsPage() {
  const { ready } = useRequireAdmin();
  const [rows, setRows] = useState<VendorProfile[]>([]);
  const [filter, setFilter] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(0);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState<{ v: VendorProfile; action: Action } | null>(null);
  const [note, setNote] = useState('');

  async function load() {
    setErr(''); setLoading(true);
    try { setRows(await api<VendorProfile[]>(`/vendor/admin/vendors${filter ? `?status=${filter}` : ''}`)); }
    catch (e) { setErr(vendorErr(e)); setRows([]); } finally { setLoading(false); }
  }
  useEffect(() => { if (ready) void load(); }, [ready, filter]);

  function act(v: VendorProfile, action: Action) { setNote(''); setPending({ v, action }); }
  async function confirm() {
    if (!pending) return;
    const { v, action } = pending;
    setBusy(v.id);
    try { await api(`/vendor/admin/vendors/${v.id}/${action}`, { method: 'POST', body: JSON.stringify({ note }) }); setPending(null); await load(); }
    catch (e) { setErr(vendorErr(e)); setPending(null); } finally { setBusy(0); }
  }
  const meta = pending ? ACTIONS[pending.action] : null;

  if (!ready) return null;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>فروشندگان</h1>
        <Link className="btn secondary sm" href="/vendor-requests">درخواست‌های کالای جدید</Link>
      </div>
      <div className="row" style={{ gap: 8 }}>
        {['', 'pending', 'approved', 'suspended', 'rejected'].map((s) => (
          <button key={s || 'all'} type="button" className={`chip ${filter === s ? 'active' : ''}`} aria-pressed={filter === s} onClick={() => setFilter(s)}>{s ? VENDOR_STATUS_FA[s] : 'همه'}</button>
        ))}
      </div>
      {err && <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>فروشگاه</th><th>تماس</th><th>نوع فروش</th><th>تحویل</th><th>وضعیت</th><th>سفارش باز</th><th>ثبت</th><th /></tr></thead>
          <tbody>
            {rows.map((v) => (
              <tr key={v.id}>
                <td><Link href={`/vendors/${v.id}`} style={{ textDecoration: 'underline' }}>{v.shop_name_fa}</Link><div className="muted" dir="ltr" style={{ fontSize: 12 }}>{v.slug}</div></td>
                <td>{v.contact_name}<div className="muted" dir="ltr" style={{ fontSize: 12 }}>{v.phone} {v.email}</div></td>
                <td>{SALES_FA[v.sales_mode] || v.sales_mode}</td>
                <td>{v.delivery_modes.map((m) => MODE_FA[m] || m).join('، ')}</td>
                <td>{VENDOR_STATUS_FA[v.status] || v.status}</td>
                <td>{v.open_suborders ?? 0}</td>
                <td>{v.created_at ? formatJalali(v.created_at) : '—'}</td>
                <td className="row" style={{ gap: 6 }}>
                  {(v.status === 'pending' || v.status === 'rejected') && <button className="btn sm" disabled={busy === v.id} onClick={() => act(v, 'approve')}>تأیید</button>}
                  {v.status === 'pending' && <button className="btn sm secondary" disabled={busy === v.id} onClick={() => act(v, 'reject')}>رد</button>}
                  {v.status === 'approved' && <button className="btn sm danger" disabled={busy === v.id} onClick={() => act(v, 'suspend')}>تعلیق</button>}
                  {v.status === 'suspended' && <button className="btn sm" disabled={busy === v.id} onClick={() => act(v, 'reactivate')}>فعال‌سازی مجدد</button>}
                </td>
              </tr>
            ))}
            {loading && Array.from({ length: 3 }).map((_, i) => <tr key={`s${i}`}><td colSpan={8}><Skeleton style={{ height: 28 }} /></td></tr>)}
            {!loading && rows.length === 0 && !err && <tr><td colSpan={8} className="muted" style={{ textAlign: 'center', padding: 24 }}>{filter ? 'فروشنده‌ای در این وضعیت نیست.' : 'هنوز درخواست فروشندگی ثبت نشده است.'}</td></tr>}
          </tbody>
        </table>
      </div>
      {meta && pending && (
        <ActionDialog open title={`${meta.title}: ${pending.v.shop_name_fa}`} body={meta.body} confirmLabel={meta.label} danger={meta.danger}
          note={note} onNote={meta.note ? setNote : undefined} noteRequired={meta.note === 'required'} noteLabel="یادداشت برای فروشنده"
          busy={busy === pending.v.id} onConfirm={confirm} onClose={() => setPending(null)} />
      )}
    </div>
  );
}
