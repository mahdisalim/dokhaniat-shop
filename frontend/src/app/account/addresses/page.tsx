'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import ConfirmDialog from '@/components/ui/ConfirmDialog';

type Addr = {
  id: number; label: string; full_name: string; phone: string;
  province: string; city: string; line1: string; postal_code: string; is_default: boolean;
};

const EMPTY: Omit<Addr, 'id'> = { label: 'خانه', full_name: '', phone: '', province: '', city: '', line1: '', postal_code: '', is_default: false };

export default function AddressesPage() {
  const toast = useToast();
  const [rows, setRows] = useState<Addr[] | null>(null);
  const [form, setForm] = useState<Omit<Addr, 'id'>>({ ...EMPTY });
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<number | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  function reload() {
    return api<Addr[]>('/orders/addresses').then(setRows).catch(() => setRows([]));
  }
  useEffect(() => { reload(); }, []);

  function startNew() {
    setEditing(null);
    setForm({ ...EMPTY, is_default: !(rows && rows.length) });
    setOpen(true);
  }
  function startEdit(a: Addr) {
    const { id, ...rest } = a;
    setEditing(id);
    setForm(rest);
    setOpen(true);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      if (editing) {
        await api(`/orders/addresses/${editing}`, { method: 'PATCH', body: JSON.stringify(form) });
        toast.push('آدرس به‌روزرسانی شد', 'ok');
      } else {
        await api('/orders/addresses', { method: 'POST', body: JSON.stringify(form) });
        toast.push('آدرس ذخیره شد', 'ok');
      }
      setOpen(false);
      await reload();
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (pendingDelete === null) return;
    setDeleteBusy(true);
    try {
      await api(`/orders/addresses/${pendingDelete}`, { method: 'DELETE' });
      toast.push('آدرس حذف شد', 'ok');
      setPendingDelete(null);
      await reload();
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setDeleteBusy(false);
    }
  }

  async function makeDefault(id: number) {
    try {
      await api(`/orders/addresses/${id}`, { method: 'PATCH', body: JSON.stringify({ is_default: true }) });
      await reload();
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    }
  }

  function set<K extends keyof Omit<Addr, 'id'>>(k: K, v: Omit<Addr, 'id'>[K]) {
    setForm((f) => ({ ...f, [k]: v }));
  }

  return (
    <div className="stack fade-up">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>آدرس‌ها</h1>
        <button type="button" className="btn sm" onClick={startNew}>افزودن آدرس</button>
      </div>
      <p className="muted" style={{ margin: 0 }}>آدرس پیش‌فرض در مرحله تسویه استفاده می‌شود.</p>
      {!rows && <div className="card skeleton" style={{ height: 140 }} />}
      {rows && !rows.length && !open && <p className="muted">هنوز آدرسی ثبت نشده است.</p>}
      {rows?.map((a) => (
        <article key={a.id} className="card stack">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{a.label || 'آدرس'}</strong>
            {a.is_default ? <span className="badge trust">پیش‌فرض</span> : null}
          </div>
          <div>{[a.full_name, a.phone].filter(Boolean).join(' — ')}</div>
          <div>{[a.province, a.city, a.line1, a.postal_code].filter(Boolean).join('، ')}</div>
          <div className="row">
            {!a.is_default && <button type="button" className="btn secondary sm" onClick={() => makeDefault(a.id)}>انتخاب به‌عنوان پیش‌فرض</button>}
            <button type="button" className="btn secondary sm" onClick={() => startEdit(a)}>ویرایش</button>
            <button type="button" className="btn secondary sm" onClick={() => setPendingDelete(a.id)}>حذف</button>
          </div>
        </article>
      ))}
      <ConfirmDialog
        open={pendingDelete !== null}
        title="حذف آدرس"
        message="این آدرس حذف شود؟"
        confirmLabel="حذف آدرس"
        busy={deleteBusy}
        onCancel={() => setPendingDelete(null)}
        onConfirm={remove}
      />
      {open && (
        <form className="card stack" onSubmit={save}>
          <h2 className="account-section-title">{editing ? 'ویرایش آدرس' : 'آدرس جدید'}</h2>
          <label className="label" htmlFor="alabel">عنوان</label>
          <input id="alabel" className="input" value={form.label} onChange={(e) => set('label', e.target.value)} />
          <label className="label" htmlFor="aname">تحویل‌گیرنده</label>
          <input id="aname" className="input" value={form.full_name} onChange={(e) => set('full_name', e.target.value)} />
          <label className="label" htmlFor="aphone">موبایل</label>
          <input id="aphone" className="input" dir="ltr" value={form.phone} onChange={(e) => set('phone', e.target.value)} />
          <div className="row" style={{ gap: 12 }}>
            <div style={{ flex: 1 }}>
              <label className="label" htmlFor="aprov">استان</label>
              <input id="aprov" className="input" value={form.province} onChange={(e) => set('province', e.target.value)} />
            </div>
            <div style={{ flex: 1 }}>
              <label className="label" htmlFor="acity">شهر</label>
              <input id="acity" className="input" value={form.city} onChange={(e) => set('city', e.target.value)} required />
            </div>
          </div>
          <label className="label" htmlFor="aline">نشانی</label>
          <textarea id="aline" className="input" value={form.line1} onChange={(e) => set('line1', e.target.value)} required rows={3} />
          <label className="label" htmlFor="apostal">کد پستی</label>
          <input id="apostal" className="input" dir="ltr" value={form.postal_code} onChange={(e) => set('postal_code', e.target.value)} />
          <label className="row" style={{ gap: 8 }}>
            <input type="checkbox" checked={form.is_default} onChange={(e) => set('is_default', e.target.checked)} />
            آدرس پیش‌فرض
          </label>
          <div className="row">
            <button className="btn" type="submit" disabled={busy}>ذخیره</button>
            <button type="button" className="btn secondary" onClick={() => setOpen(false)}>انصراف</button>
          </div>
        </form>
      )}
    </div>
  );
}
