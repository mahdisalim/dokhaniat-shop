'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { vendorErr } from '@/lib/vendors';
import ActionDialog from '@/components/admin/ActionDialog';
import ProductPicker, { type PickedProduct } from '@/components/admin/ProductPicker';

type Req = { id: number; name_fa: string; brand: string; category_hint: string; description_fa: string; reference_url: string; suggested_price_toman: number | null; status: string; catalog_product_id: number | null; admin_note: string; created_at: string | null; vendor: { id: number; shop_name_fa: string; slug: string } };
const ST: Record<string, string> = { pending: 'در انتظار', approved: 'تأیید شده', rejected: 'رد شده' };

export default function VendorRequestsPage() {
  const { ready } = useRequireAdmin();
  const [rows, setRows] = useState<Req[]>([]);
  const [status, setStatus] = useState('pending');
  const [err, setErr] = useState('');
  const [dlg, setDlg] = useState<{ r: Req; mode: 'approve' | 'reject' } | null>(null);
  const [picked, setPicked] = useState<PickedProduct | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    setErr('');
    try { setRows(await api<Req[]>(`/vendor/admin/product-requests?status=${status}`)); } catch (e) { setErr(vendorErr(e)); setRows([]); }
  }
  useEffect(() => { if (ready) void load(); }, [ready, status]);
  function approve(r: Req) { setPicked(null); setNote(''); setDlg({ r, mode: 'approve' }); }
  function reject(r: Req) { setNote(''); setDlg({ r, mode: 'reject' }); }
  async function confirm() {
    if (!dlg) return;
    setBusy(true);
    try {
      const body = dlg.mode === 'approve' ? { catalog_product_id: picked?.id, note } : { note };
      await api(`/vendor/admin/product-requests/${dlg.r.id}/${dlg.mode}`, { method: 'POST', body: JSON.stringify(body) });
      setDlg(null); await load();
    } catch (e) { setErr(vendorErr(e)); } finally { setBusy(false); }
  }
  if (!ready) return null;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>درخواست‌های کالای جدید فروشندگان</h1>
        <Link className="btn secondary sm" href="/products">کالاها</Link>
      </div>
      <div className="row" style={{ gap: 8 }}>{['pending', 'approved', 'rejected', ''].map((s) => (
        <button key={s || 'all'} className={`chip ${status === s ? 'active' : ''}`} aria-pressed={status === s} onClick={() => setStatus(s)}>{s ? ST[s] : 'همه'}</button>))}</div>
      {err && <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>{err}</div>}
      <div className="table-wrap"><ResponsiveTable className="table">
        <thead><tr><th>کالا</th><th>فروشنده</th><th>جزئیات</th><th>قیمت پیشنهادی</th><th>وضعیت</th><th>تاریخ</th><th scope="col">عملیات</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id}>
            <td>{r.name_fa}<div className="muted" style={{ fontSize: 12 }}>{r.brand} {r.category_hint}</div></td>
            <td><Link href={`/vendors/${r.vendor.id}`} style={{ textDecoration: 'underline' }}>{r.vendor.shop_name_fa}</Link></td>
            <td style={{ maxWidth: 260 }}>{r.description_fa}{r.reference_url && <div dir="ltr" className="muted" style={{ fontSize: 12, wordBreak: 'break-all' }}>{r.reference_url}</div>}</td>
            <td>{r.suggested_price_toman ? r.suggested_price_toman.toLocaleString('fa-IR') : '—'}</td>
            <td>{ST[r.status] || r.status}{r.catalog_product_id ? ` (#${r.catalog_product_id})` : ''}{r.admin_note && <div className="muted" style={{ fontSize: 12 }}>{r.admin_note}</div>}</td>
            <td>{r.created_at ? formatJalali(r.created_at) : '—'}</td>
            <td className="row" style={{ gap: 6 }}>{r.status === 'pending' && <><button className="btn sm" onClick={() => approve(r)}>تأیید</button><button className="btn sm secondary" onClick={() => reject(r)}>رد</button></>}</td>
          </tr>))}
          {rows.length === 0 && !err && <tr><td colSpan={7} className="muted" style={{ textAlign: 'center', padding: 24 }}>درخواستی در این وضعیت نیست.</td></tr>}</tbody>
      </ResponsiveTable></div>
      {dlg && (
        <ActionDialog open title={dlg.mode === 'approve' ? `تأیید درخواست «${dlg.r.name_fa}»` : `رد درخواست «${dlg.r.name_fa}»`}
          body={dlg.mode === 'approve' ? 'کالای مرجع متناظر را انتخاب کنید (اگر نیست، ابتدا آن را در «کالاها» بسازید). فروشنده سپس روی همان کالا پیشنهاد ثبت می‌کند.' : 'فروشنده دلیل را در پنل خود می‌بیند.'}
          confirmLabel={dlg.mode === 'approve' ? 'تأیید و اتصال' : 'رد درخواست'} danger={dlg.mode === 'reject'}
          note={note} onNote={setNote} noteRequired={dlg.mode === 'reject'} noteLabel="یادداشت برای فروشنده"
          busy={busy} confirmDisabled={dlg.mode === 'approve' && !picked} onConfirm={confirm} onClose={() => setDlg(null)}>
          {dlg.mode === 'approve' && (picked
            ? <div className="row" style={{ justifyContent: 'space-between' }}><span>کالای مرجع: <strong>{picked.name_fa}</strong> <span className="muted" dir="ltr">{picked.sku}</span></span><button type="button" className="btn sm secondary" onClick={() => setPicked(null)}>تغییر</button></div>
            : <ProductPicker onPick={setPicked} placeholder="جست‌وجوی کالای مرجع…" />)}
        </ActionDialog>
      )}
    </div>
  );
}
