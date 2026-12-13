'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import LocationSelect from '@/components/LocationSelect';
import iranLocations from '@/data/iran-locations.json';

type Addr = {
  id: number; label: string; full_name: string; phone: string;
  province: string; city: string; line1: string; postal_code: string; is_default: boolean;
};

const EMPTY: Omit<Addr, 'id'> = { label: 'خانه', full_name: '', phone: '', province: '', city: '', line1: '', postal_code: '', is_default: false };
const asciiDigits = (v: string) => v.replace(/[۰-۹٠-٩]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'.indexOf(d) % 10));
const postalValue = (v: string) => asciiDigits(v).replace(/[\s\-‐‑‒–—]/g, '');
const mobileValue = (v: string) => asciiDigits(v).replace(/[\s()\-‐‑‒–—]/g, '');
const validPostal = (v: string) => /^\d{10}$/.test(postalValue(v));
const validMobile = (v: string) => /^09\d{9}$/.test(mobileValue(v));
const safeNext = (v: string | null) => v && v.startsWith('/') && !v.startsWith('//') && !v.includes('\\') ? v : '';

export default function AddressesPage() {
  const router = useRouter();
  const toast = useToast();
  const [rows, setRows] = useState<Addr[] | null>(null);
  const [form, setForm] = useState<Omit<Addr, 'id'>>({ ...EMPTY });
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<number | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [returnTo, setReturnTo] = useState('');
  const [submitted, setSubmitted] = useState(false);

  function reload() {
    return api<Addr[]>('/orders/addresses').then((items) => { setRows(items); return items; }).catch(() => { setRows([]); return []; });
  }
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    setReturnTo(safeNext(query.get('next')));
    reload().then((items) => {
      if (query.get('new') === '1') {
        setEditing(null);
        setForm({ ...EMPTY, is_default: !items.length });
        setOpen(true);
      } else {
        const editId = Number(query.get('edit') || 0);
        const address = items.find((item) => item.id === editId);
        if (address) {
          const { id, ...rest } = address;
          setEditing(id);
          setForm(rest);
          setOpen(true);
        }
      }
    });
  }, []);

  function startNew() {
    setEditing(null);
    setForm({ ...EMPTY, is_default: !(rows && rows.length) });
    setSubmitted(false);
    setOpen(true);
  }
  function startEdit(a: Addr) {
    const { id, ...rest } = a;
    setEditing(id);
    setForm(rest);
    setSubmitted(false);
    setOpen(true);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    if (!form.full_name.trim() || !validMobile(form.phone) || !form.city.trim() || !form.line1.trim() || !validPostal(form.postal_code)) return;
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
      if (returnTo) router.replace(returnTo);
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

  const provinceId = iranLocations.provinces.find((province) => province.name === form.province)?.id;
  const cityOptions = Array.from(new Set(iranLocations.cities
    .filter((city) => provinceId === undefined || city.provinceId === provinceId)
    .map((city) => city.name)));
  const provinceOptions = iranLocations.provinces.map((province) => province.name);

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
          {!validPostal(a.postal_code) && <div className="field-error" role="alert">کد پستی این آدرس ثبت نشده یا معتبر نیست؛ پیش از خرید آن را ویرایش کنید.</div>}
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
        <form className="card stack" onSubmit={save} noValidate>
          <h2 className="account-section-title">{editing ? 'ویرایش آدرس' : 'آدرس جدید'}</h2>
          <label className="label" htmlFor="alabel">عنوان</label>
          <input id="alabel" className="input" value={form.label} onChange={(e) => set('label', e.target.value)} />
          <label className="label" htmlFor="aname">تحویل‌گیرنده</label>
          <input id="aname" className={submitted && !form.full_name.trim() ? 'input invalid' : 'input'} value={form.full_name} onChange={(e) => set('full_name', e.target.value)} required aria-invalid={submitted && !form.full_name.trim() || undefined} />
          {submitted && !form.full_name.trim() && <div className="field-error">نام تحویل‌گیرنده الزامی است.</div>}
          <label className="label" htmlFor="aphone">موبایل</label>
          <input id="aphone" className={submitted && !validMobile(form.phone) ? 'input invalid' : 'input'} dir="ltr" type="tel" inputMode="numeric" value={form.phone} onChange={(e) => set('phone', mobileValue(e.target.value))} required aria-invalid={submitted && !validMobile(form.phone) || undefined} />
          {submitted && !validMobile(form.phone) && <div className="field-error">شمارهٔ موبایل باید با ۰۹ شروع شود و ۱۱ رقم باشد.</div>}
          <div className="row" style={{ gap: 12 }}>
            <LocationSelect id="aprov" label="استان" options={provinceOptions} value={form.province} onChange={(value) => set('province', value)} />
            <LocationSelect id="acity" label="شهر" options={cityOptions} value={form.city} onChange={(value) => set('city', value)} required invalid={submitted && !form.city.trim()} />
          </div>
          {submitted && !form.city.trim() && <div className="field-error">شهر الزامی است.</div>}
          <label className="label" htmlFor="aline">نشانی</label>
          <textarea id="aline" className={submitted && !form.line1.trim() ? 'input invalid' : 'input'} value={form.line1} onChange={(e) => set('line1', e.target.value)} required rows={3} aria-invalid={submitted && !form.line1.trim() || undefined} />
          {submitted && !form.line1.trim() && <div className="field-error">نشانی کامل الزامی است.</div>}
          <label className="label" htmlFor="apostal">کد پستی</label>
          <input id="apostal" className={submitted && !validPostal(form.postal_code) ? 'input invalid' : 'input'} dir="ltr" inputMode="numeric" maxLength={10} value={form.postal_code} onChange={(e) => set('postal_code', postalValue(e.target.value))} required aria-describedby="apostal-help" aria-invalid={submitted && !validPostal(form.postal_code) || undefined} />
          <small id="apostal-help" className="muted">۱۰ رقم؛ فاصله و خط تیره پذیرفته می‌شود.</small>
          {submitted && !validPostal(form.postal_code) && <div className="field-error">کد پستی باید پس از حذف فاصله و خط تیره دقیقاً ۱۰ رقم باشد.</div>}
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
