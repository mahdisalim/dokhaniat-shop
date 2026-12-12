'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { ROLES, ROLE_FA, isSuperAdmin } from '@/lib/roles';
import { BRAND } from '@/lib/brand';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import type { AdminUser } from '@/components/admin/UserPicker';
import { apiPage, downloadCsv, qs, todayStamp } from '@/lib/listing';
import { useConfirm } from '@/context/ConfirmContext';


export default function UsersPage() {
  const { auth, ready } = useRequireAdmin();
  const toast = useToast();
  const [rows, setRows] = useState<AdminUser[]>([]);
  const [q, setQ] = useState('');
  const [role, setRole] = useState('');
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const confirm = useConfirm();

  async function refresh() {
    const r = await apiPage<AdminUser>(`/auth/admin/users${qs({ limit: 100, q: q.trim(), role })}`);
    setRows(Array.isArray(r.items) ? r.items : []);
    setTotal(r.total);
    setNext(r.next);
  }

  async function more() {
    if (!next) return;
    setMoreBusy(true);
    try {
      const r = await apiPage<AdminUser>(`/auth/admin/users${qs({ limit: 100, q: q.trim(), role, before_id: next })}`);
      setRows((xs) => [...xs, ...r.items.filter((x) => !xs.some((y) => y.id === x.id))]);
      setNext(r.next);
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setMoreBusy(false); }
  }

  async function exportCsv() {
    try { await downloadCsv(`/auth/admin/users/export.csv${qs({ q: q.trim(), role })}`, `${BRAND.key}-customers-${todayStamp()}.csv`); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  useEffect(() => {
    if (!ready) return;
    const t = setTimeout(() => { refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, 250);
    return () => clearTimeout(t);
  }, [ready, q, role]); // eslint-disable-line

  const adminCount = rows.filter((u) => isSuperAdmin(u.role) && u.is_active).length;
  // The current filter may hide other admins; still treat "can't lose last shown admin" plus server 409 as the real guard.

  async function patch(u: AdminUser, body: { role?: string; is_active?: boolean }) {
    const losing = isSuperAdmin(u.role) && u.is_active && ((body.role !== undefined && !isSuperAdmin(body.role)) || body.is_active === false);
    const deactivating = body.is_active === false;
    if ((losing || deactivating || isSuperAdmin(body.role)) && !(await confirm({
      title: (body.role !== undefined && !isSuperAdmin(body.role) && isSuperAdmin(u.role)) ? 'خروج از نقش مدیر' : isSuperAdmin(body.role) ? 'دادن نقش مدیر' : 'غیرفعال کردن کاربر',
      message: (body.role !== undefined && !isSuperAdmin(body.role) && isSuperAdmin(u.role))
        ? `«${u.full_name || u.email || u.id}» دیگر به پنل مدیریت دسترسی ندارد.`
        : isSuperAdmin(body.role)
          ? `«${u.full_name || u.email || u.id}» به همه‌ی بخش‌های پنل مدیریت دسترسی پیدا می‌کند.`
          : `«${u.full_name || u.email || u.id}» دیگر نمی‌تواند وارد شود.`,
      danger: !isSuperAdmin(body.role),
    }))) { await refresh(); return; }
    try {
      await api(`/auth/admin/users/${u.id}`, { method: 'PATCH', body: JSON.stringify(body) });
      toast.push('ذخیره شد', 'ok');
      await refresh();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>کاربران و نقش‌ها</h1>
      <p className="muted" style={{ margin: 0 }}>رمز عبور در این صفحه نمایش داده نمی‌شود. آخرین مدیر را نمی‌توان از نقش مدیریت خارج یا غیرفعال کرد.</p>
      <div className="card row" style={{ flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <input className="input" style={{ width: 240 }} aria-label="جستجوی کاربران" placeholder="جستجوی نام، ایمیل، موبایل یا شناسه" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="input" style={{ width: 'auto' }} value={role} onChange={(e) => setRole(e.target.value)} aria-label="نقش">
          <option value="">همه نقش‌ها</option>
          {ROLES.map((r) => <option key={r} value={r}>{ROLE_FA[r]}</option>)}
        </select>
        <span className="muted" style={{ marginInlineStart: 'auto' }}>{total != null ? `${rows.length.toLocaleString('fa-IR')} از ${total.toLocaleString('fa-IR')}` : ''}</span>
        <button type="button" className="btn sm secondary" onClick={exportCsv}>خروجی مشتریان (CSV)</button>
      </div>
      <div className="card table-wrap">
        <ResponsiveTable className="table">
          <thead><tr><th>نام</th><th>ایمیل / موبایل</th><th>نقش</th><th>وضعیت</th><th scope="col">عملیات</th></tr></thead>
          <tbody>
            {rows.map((u) => {
              const lastAdmin = isSuperAdmin(u.role) && u.is_active && adminCount <= 1 && !role && !q.trim();
              const isSelf = auth?.user_id === u.id;
              return (
                <tr key={u.id}>
                  <td>{u.full_name || 'بدون نام'} <span className="muted">#{u.id}{isSelf ? ' (شما)' : ''}</span></td>
                  <td dir="ltr">{u.email || u.phone || '—'}</td>
                  <td>
                    <select className="input" style={{ width: 'auto' }} value={u.role === 'admin' ? 'super_admin' : u.role} disabled={lastAdmin && isSuperAdmin(u.role)}
                      onChange={(e) => patch(u, { role: e.target.value })} aria-label={`نقش ${u.full_name || u.id}`}>
                      {ROLES.map((r) => <option key={r} value={r}>{ROLE_FA[r]}</option>)}
                    </select>
                  </td>
                  <td>{u.is_active ? 'فعال' : 'غیرفعال'}</td>
                  <td>
                    <button type="button" className="btn sm secondary" disabled={lastAdmin && u.is_active}
                      onClick={() => patch(u, { is_active: !u.is_active })}>
                      {u.is_active ? 'غیرفعال کردن' : 'فعال کردن'}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </ResponsiveTable>
      </div>
      {!rows.length && <p className="muted">کاربری پیدا نشد.</p>}
      {next && (
        <div className="row" style={{ justifyContent: 'center' }}>
          <button type="button" className="btn secondary" onClick={more} disabled={moreBusy}>{moreBusy ? '…' : 'نمایش کاربران بیشتر'}</button>
        </div>
      )}
    </div>
  );
}
