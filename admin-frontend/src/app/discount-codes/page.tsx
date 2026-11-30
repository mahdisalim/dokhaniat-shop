'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import { useConfirm } from '@/context/ConfirmContext';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Code = {
  id: number; code: string; kind: string; value: number; min_order_toman?: number | null;
  max_cap_toman?: number | null; valid_from?: string | null; valid_until?: string | null;
  usage_limit_total?: number | null; usage_limit_per_user?: number | null;
  restrict_user_id?: number | null; active: boolean; note?: string;
};

const empty = { code: '', kind: 'percent', value: 0, min_order_toman: '', max_cap_toman: '', valid_from: '', valid_until: '', usage_limit_total: '', usage_limit_per_user: '', restrict_user_id: '', active: true, note: '' };

export default function DiscountCodesPage() {
  const confirmDlg = useConfirm();
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [rows, setRows] = useState<Code[]>([]);
  const [form, setForm] = useState({ ...empty });
  const [busy, setBusy] = useState(false);

  function refresh() {
    return api<Code[]>('/orders/admin/discount-codes').then(setRows);
  }
  useEffect(() => { if (ready) refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line

  function num(v: string): number | null {
    const s = v.trim();
    if (!s) return null;
    const n = Number(s);
    return Number.isFinite(n) ? n : null;
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api('/orders/admin/discount-codes', {
        method: 'POST',
        body: JSON.stringify({
          code: form.code, kind: form.kind, value: Number(form.value) || 0,
          min_order_toman: num(form.min_order_toman), max_cap_toman: num(form.max_cap_toman),
          valid_from: form.valid_from || null, valid_until: form.valid_until || null,
          usage_limit_total: num(form.usage_limit_total), usage_limit_per_user: num(form.usage_limit_per_user),
          restrict_user_id: num(form.restrict_user_id), active: form.active, note: form.note,
        }),
      });
      setForm({ ...empty });
      toast.push('کد ساخته شد', 'ok');
      await refresh();
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally { setBusy(false); }
  }

  async function toggle(c: Code) {
    await api(`/orders/admin/discount-codes/${c.id}`, { method: 'PATCH', body: JSON.stringify({ active: !c.active }) });
    await refresh();
  }
  async function remove(c: Code) {
    if (!(await confirmDlg({ title: `حذف کد تخفیف ${c.code}`, message: 'کد حذف می‌شود و دیگر قابل استفاده نیست. سفارش‌های قبلی تغییری نمی‌کنند.', danger: true, confirmLabel: 'حذف' }))) return;
    await api(`/orders/admin/discount-codes/${c.id}`, { method: 'DELETE' });
    await refresh();
  }

  if (!ready) return <p className="muted">…</p>;
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>کدهای تخفیف</h1>
      <form className="card stack" onSubmit={create}>
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          <label className="label">کد <input className="input" dir="ltr" required value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} /></label>
          <label className="label">نوع
            <select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              <option value="percent">درصد</option>
              <option value="fixed">مبلغ ثابت (تومان)</option>
            </select>
          </label>
          <label className="label">مقدار <input className="input" type="number" min={0} value={form.value} onChange={(e) => setForm({ ...form, value: Number(e.target.value) })} /></label>
          <label className="label">حداقل سفارش <input className="input" value={form.min_order_toman} onChange={(e) => setForm({ ...form, min_order_toman: e.target.value })} /></label>
          <label className="label">سقف تخفیف <input className="input" value={form.max_cap_toman} onChange={(e) => setForm({ ...form, max_cap_toman: e.target.value })} /></label>
          <label className="label">از <input className="input" type="datetime-local" value={form.valid_from} onChange={(e) => setForm({ ...form, valid_from: e.target.value })} /></label>
          <label className="label">تا <input className="input" type="datetime-local" value={form.valid_until} onChange={(e) => setForm({ ...form, valid_until: e.target.value })} /></label>
          <label className="label">سقف کل <input className="input" value={form.usage_limit_total} onChange={(e) => setForm({ ...form, usage_limit_total: e.target.value })} /></label>
          <label className="label">سقف هر کاربر <input className="input" value={form.usage_limit_per_user} onChange={(e) => setForm({ ...form, usage_limit_per_user: e.target.value })} /></label>
          <label className="label">محدود به user_id <input className="input" value={form.restrict_user_id} onChange={(e) => setForm({ ...form, restrict_user_id: e.target.value })} /></label>
        </div>
        <label className="label">یادداشت <input className="input" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
        <button className="btn" type="submit" disabled={busy}>ساخت کد</button>
      </form>
      <div className="card table-wrap">
        <ResponsiveTable>
          <thead><tr><th>کد</th><th>نوع</th><th>مقدار</th><th>فعال</th><th scope="col">عملیات</th></tr></thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id}>
                <td dir="ltr">{c.code}</td>
                <td>{c.kind === 'percent' ? `${c.value}٪` : formatToman(c.value)}</td>
                <td>{c.min_order_toman ? `حداقل ${formatToman(c.min_order_toman)}` : '—'}</td>
                <td>{c.active ? 'بله' : 'خیر'}</td>
                <td className="row" style={{ gap: 6 }}>
                  <button type="button" className="btn sm secondary" onClick={() => toggle(c)}>{c.active ? 'غیرفعال' : 'فعال'}</button>
                  <button type="button" className="btn sm danger" onClick={() => remove(c)}>حذف</button>
                </td>
              </tr>
            ))}
          </tbody>
        </ResponsiveTable>
      </div>
    </div>
  );
}
