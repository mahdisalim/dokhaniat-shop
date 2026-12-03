'use client';

import { useEffect, useRef, useState } from 'react';
import { api, authFetch } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

export type DocumentKind = { code: string; label_fa: string };
export type BusinessDocument = { id: number; kind: string; mime: string; size: number };
export type AccessStatus = 'requested' | 'approved' | 'rejected' | 'suspended' | 'withdrawn';
export type AccessItem = { id: number; vendor_id: number; status: AccessStatus; reason?: string; requested_at: string };
export const ACCESS_LABEL = {
  requested: 'در انتظار تأیید فروشنده', approved: 'عمده: برای شما فعال', rejected: 'رد شد',
  suspended: 'عمده از این فروشنده فعلاً ممکن نیست', withdrawn: 'لغو شد',
};
export type WholesaleConditions = {
  store_name: string; suspended: boolean; min_order_toman: number | null; required_docs: string[];
};

export async function showBusinessFile(path: string) {
  const response = await authFetch(path, { cache: 'no-store' });
  if (!response.ok) throw new Error('دریافت فایل ناموفق بود');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = 'business-document';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function DocumentPreview({ file }: { file: BusinessDocument }) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    let active = true;
    let local = '';
    authFetch(`/orders/b2b/me/documents/${file.id}/file`, { cache: 'no-store' }).then(async (response) => {
      if (!response.ok) throw new Error('دریافت فایل ناموفق بود');
      const blob = await response.blob();
      if (active) { local = URL.createObjectURL(blob); setUrl(local); }
    }).catch((err: Error) => { if (active) setError(err.message); });
    return () => { active = false; if (local) URL.revokeObjectURL(local); };
  }, [open, file.id]);
  return <div className="stack">
    <button className="btn ghost sm" type="button" aria-expanded={open} onClick={() => {
      setOpen(!open); setUrl(''); setError('');
    }}>{open ? 'بستن پیش‌نمایش' : 'پیش‌نمایش مدرک'}</button>
    {error && <span role="alert">{error}</span>}
    {url && (file.mime === 'application/pdf'
      ? <iframe title="پیش‌نمایش مدرک" sandbox="" src={url} style={{ maxWidth: '100%' }} />
      : <img alt="پیش‌نمایش مدرک" src={url} style={{ maxWidth: '100%' }} />)}
  </div>;
}

export default function WholesaleRequest({ vendorId, documents, kinds, close, onSent }: {
  vendorId: number;
  documents: BusinessDocument[];
  kinds: DocumentKind[];
  close: () => void;
  onSent: (item: AccessItem) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const [conditions, setConditions] = useState<WholesaleConditions | null>(null);
  const [files, setFiles] = useState(documents);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [fileError, setFileError] = useState<Record<string, string>>({});
  const missing = (conditions?.required_docs || []).filter((kind) => !files.some((file) => file.kind === kind));

  function load() {
    setError('');
    api<WholesaleConditions>(`/orders/wholesale/vendors/${vendorId}/conditions`, { auth: false })
      .then(setConditions).catch((err: Error) => setError(err.message));
  }

  useEffect(() => {
    dialog.current?.showModal();
    load();
  }, [vendorId]);

  async function upload(kind: string, file?: File) {
    if (!file) return;
    setBusy(true);
    setFileError((errors) => ({ ...errors, [kind]: '' }));
    try {
      const body = new FormData();
      body.set('kind', kind);
      body.set('file', file);
      const saved = await api<BusinessDocument>('/orders/b2b/me/documents', { method: 'POST', body });
      setFiles((current) => [...current, saved]);
    } catch (err) {
      setFileError((errors) => ({ ...errors, [kind]: (err as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function remove(file: BusinessDocument) {
    setBusy(true);
    try {
      await api(`/orders/b2b/me/documents/${file.id}`, { method: 'DELETE' });
      setFiles((current) => current.filter((entry) => entry.id !== file.id));
    } catch (err) {
      setFileError((errors) => ({ ...errors, [file.kind]: (err as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function send(event: React.FormEvent) {
    event.preventDefault();
    if (!conditions || conditions.suspended || missing.length || busy) return;
    setBusy(true);
    setError('');
    try {
      const result = await api<AccessItem>('/orders/wholesale/access', {
        method: 'POST', body: JSON.stringify({ vendor_id: vendorId, note }),
      });
      toast.push(`درخواست برای ${conditions.store_name} فرستاده شد`, 'ok');
      onSent(result);
      dialog.current?.close();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <dialog ref={dialog} onClose={close} className="card wholesale-request-dialog" aria-labelledby="wholesale-request-title">
      <form className="stack" onSubmit={send}>
        <h2 id="wholesale-request-title">{conditions ? `درخواست خرید عمده از ${conditions.store_name}` : 'درخواست خرید عمده'}</h2>
        {!conditions && !error && <div className="skeleton" style={{ height: 110 }} />}
        {error && <p role="alert">{error}</p>}
        {error && !conditions && <button className="btn secondary" type="button" onClick={load}>تلاش دوباره</button>}
        {conditions?.suspended && <p role="status">عمده از این فروشنده فعلاً ممکن نیست</p>}
        {conditions && !conditions.suspended && (
          <>
            {conditions.min_order_toman !== null && <span>حداقل خرید {formatToman(conditions.min_order_toman)} تومان</span>}
            {conditions.required_docs.length > 0 && <fieldset className="stack">
              <legend>مدارکی که این فروشنده می‌خواهد</legend>
              {conditions.required_docs.map((kind) => {
                const label = kinds.find((option) => option.code === kind)?.label_fa || kind;
                const current = files.filter((entry) => entry.kind === kind);
                return <div key={kind} className="stack">
                  <strong>{label}</strong>
                  {current.map((file) => <div key={file.id} className="row">
                    <DocumentPreview file={file} />
                    <span>✓ {Math.ceil(file.size / 1024).toLocaleString('fa-IR')} کیلوبایت</span>
                    <button className="btn ghost sm" type="button" onClick={() => void showBusinessFile(
                      `/orders/b2b/me/documents/${file.id}/file`,
                    ).catch((err: Error) => setFileError((errors) => ({ ...errors, [kind]: err.message })))}>دریافت فایل</button>
                    <button className="btn ghost sm" type="button" disabled={busy} onClick={() => void remove(file)}>حذف</button>
                  </div>)}
                  {!current.length && <label className="stack">
                    افزودن فایل {label}
                    <input type="file" className="input" disabled={busy} accept="application/pdf,image/jpeg,image/png,image/webp"
                      onChange={(event) => void upload(kind, event.currentTarget.files?.[0])} />
                  </label>}
                  {!current.length && <label>عکس گرفتن
                    <input type="file" className="input" disabled={busy} accept="image/jpeg,image/png,image/webp" capture="environment"
                      onChange={(event) => void upload(kind, event.currentTarget.files?.[0])} />
                  </label>}
                  {fileError[kind] && <p role="alert">{fileError[kind]}</p>}
                </div>;
              })}
            </fieldset>}
            <label className="stack">
              پیام به فروشنده (اختیاری)
              <textarea className="input" value={note} maxLength={200} onChange={(event) => setNote(event.target.value)} />
            </label>
            {!!missing.length && <p className="muted">مدارک درخواستی فروشنده را اضافه کنید.</p>}
            <button type="submit" className="btn" disabled={busy || !!missing.length}>ارسال درخواست</button>
          </>
        )}
        <button type="button" className="btn ghost" onClick={() => dialog.current?.close()}>بستن</button>
      </form>
    </dialog>
  );
}
