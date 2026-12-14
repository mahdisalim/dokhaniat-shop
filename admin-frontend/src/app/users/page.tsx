'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { isSuperAdmin } from '@/lib/roles';
import { BRAND } from '@/lib/brand';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import type { AdminUser } from '@/components/admin/UserPicker';
import { apiPage, downloadCsv, qs, todayStamp } from '@/lib/listing';
import { useConfirm } from '@/context/ConfirmContext';

const REALMS = [
  { value: 'customer', label: 'مشتری' },
  { value: 'creator', label: 'تولیدکننده' },
  { value: 'seller', label: 'فروشنده' },
  { value: 'admin', label: 'مدیر' },
];

export default function UsersPage() {
  const { auth, ready } = useRequireAdmin();
  const toast = useToast();
  const [rows, setRows] = useState<AdminUser[]>([]);
  const [q, setQ] = useState('');
  const [realm, setRealm] = useState('customer');
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const confirm = useConfirm();

  async function refresh() {
    const r = await apiPage<AdminUser>(`/auth/admin/users${qs({ limit: 100, q: q.trim(), realm })}`);
    setRows(Array.isArray(r.items) ? r.items : []);
    setTotal(r.total);
    setNext(r.next);
  }

  async function more() {
    if (!next) return;
    setMoreBusy(true);
    try {
      const r = await apiPage<AdminUser>(`/auth/admin/users${qs({ limit: 100, q: q.trim(), realm, before_id: next })}`);
      setRows((xs) => [...xs, ...r.items.filter((x) => !xs.some((y) => y.id === x.id && y.realm === x.realm))]);
      setNext(r.next);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setMoreBusy(false); }
  }

  async function exportCsv() {
    try { await downloadCsv(`/auth/admin/users/export.csv${qs({ q: q.trim(), realm })}`, `${BRAND.key}-${realm}-${todayStamp()}.csv`); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  useEffect(() => {
    if (!ready) return;
    const t = setTimeout(() => { refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, 250);
    return () => clearTimeout(t);
  }, [ready, q, realm]); // eslint-disable-line

  const activeAdmins = realm === 'admin' ? rows.filter((u) => isSuperAdmin(u.role) && u.is_active).length : 0;

  async function setActive(user: AdminUser, active: boolean) {
    const lastAdmin = realm === 'admin' && isSuperAdmin(user.role) && user.is_active && active === false && activeAdmins <= 1 && !q.trim();
    if (!(await confirm({
      title: active ? 'فعال‌کردن کاربر' : 'غیرفعال‌کردن کاربر',
      message: lastAdmin
        ? `این حساب ممکن است آخرین مدیر فعال باشد. سرور نیز این مورد را کنترل می‌کند.`
        : active ? `ورود «${user.full_name || user.email || user.id}» دوباره فعال می‌شود.`
          : `«${user.full_name || user.email || user.id}» دیگر نمی‌تواند وارد این سامانه شود.`,
      danger: !active,
    }))) { await refresh(); return; }
    try {
      await api(`/auth/admin/users/${user.id}?realm=${user.realm || realm}`, { method: 'PATCH', body: JSON.stringify({ is_active: active }) });
      toast.push('ذخیره شد', 'ok');
      await refresh();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  if (!ready) return <p className="muted">در حال بارگذاری…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>حساب‌ها</h1>
      <p className="muted" style={{ margin: 0 }}>هر حساب فقط در سامانهٔ خودش مدیریت می‌شود؛ شناسه‌ها بین سامانه‌ها مستقل‌اند.</p>
      <div className="card row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <input className="input" style={{ width: 240 }} aria-label="جست‌وجوی کاربران" placeholder="نام، ایمیل، موبایل یا شناسه" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="input" style={{ width: 'auto' }} value={realm} onChange={(e) => setRealm(e.target.value)} aria-label="سامانهٔ حساب">
          {REALMS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </select>
        <span className="muted" style={{ marginInlineStart: 'auto' }}>{total != null ? `${rows.length.toLocaleString('fa-IR')} از ${total.toLocaleString('fa-IR')}` : ''}</span>
        <button type="button" className="btn sm secondary" onClick={exportCsv}>دریافت CSV</button>
      </div>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>نام و شناسه</th><th>ایمیل / موبایل</th><th>سامانه</th><th>نقش</th><th>وضعیت</th><th scope="col">عملیات</th></tr></thead>
          <tbody>
            {rows.map((u) => {
              const isSelf = (u.realm || realm) === 'admin' && auth?.user_id === u.id;
              const lastAdmin = realm === 'admin' && isSuperAdmin(u.role) && u.is_active && activeAdmins <= 1 && !q.trim();
              return (
                <tr key={`${u.realm || realm}-${u.id}`}>
                  <td>{u.full_name || 'بدون نام'} <span className="muted">#{u.id}{isSelf ? ' (شما)' : ''}</span></td>
                  <td dir="ltr">{u.email || u.phone || '—'}</td>
                  <td>{REALMS.find((r) => r.value === (u.realm || realm))?.label || u.realm || realm}</td>
                  <td>{u.role === 'admin' ? 'super_admin' : u.role}</td>
                  <td>{u.is_active ? 'فعال' : 'غیرفعال'}</td>
                  <td>
                    <button type="button" className="btn sm secondary" disabled={lastAdmin && u.is_active}
                      onClick={() => setActive(u, !u.is_active)}>
                      {u.is_active ? 'غیرفعال‌کردن' : 'فعال‌کردن'}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </ResponsiveTable>
      </div>
      {!rows.length && <p className="muted">حسابی پیدا نشد.</p>}
      {next && <div className="row" style={{ justifyContent: 'center' }}>
        <button type="button" className="btn secondary" onClick={more} disabled={moreBusy}>{moreBusy ? '…' : 'نمایش حساب‌های بیشتر'}</button>
      </div>}
    </div>
  );
}
