'use client';
import { useState } from 'react';
import { authFetch, loadAuth } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

export default function ImportPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importResult, setImportResult] = useState<unknown>(null);

  async function runImport(dry: boolean) {
    if (!importFile) { toast.push('فایل انتخاب کنید', 'danger'); return; }
    const fd = new FormData();
    fd.append('file', importFile);
    const res = await authFetch(`/catalog/admin/import/csv?dry_run=${dry}`, { method: 'POST', body: fd });
    const data = await res.json();
    setImportResult(data);
    if (!res.ok) toast.push('خطا در وارد کردن', 'danger');
    else toast.push(dry ? 'پیش‌نمایش آماده' : 'اعمال شد', 'ok');
  }

  async function uploadImages(file: File) {
    const fd = new FormData();
    fd.append('file', file);
    const res = await authFetch('/catalog/admin/import/images-zip', { method: 'POST', body: fd });
    const data = await res.json();
    setImportResult(data);
    toast.push(res.ok ? 'تصاویر آپلود شد' : 'خطا', res.ok ? 'ok' : 'danger');
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>وارد کردن</h1>
      <div className="card stack">
        <h2 style={{ margin: 0, fontSize: 18 }}>وارد کردن CSV / Excel</h2>
        <p className="muted">قالب را دانلود کنید، پر کنید، پیش‌نمایش بگیرید، سپس اعمال کنید. Upsert با SKU.</p>
        <a className="btn secondary" href="/templates/catalog-import.csv" download>دانلود قالب CSV</a>
        <input type="file" aria-label="انتخاب فایل CSV کالاها" accept=".csv,text/csv" onChange={(e) => setImportFile(e.target.files?.[0] || null)} />
        <div className="row">
          <button type="button" className="btn secondary" onClick={() => runImport(true)}>پیش‌نمایش / Dry-run</button>
          <button type="button" className="btn" onClick={() => runImport(false)}>اعمال</button>
        </div>
        <h3 style={{ marginBottom: 0 }}>آپلود ZIP تصاویر (نام = SKU)</h3>
        <input type="file" aria-label="انتخاب فایل ZIP تصاویر کالاها" accept=".zip" onChange={(e) => e.target.files?.[0] && uploadImages(e.target.files[0])} />
        {importResult != null && (
          <pre style={{ overflow: 'auto', maxHeight: 280, fontSize: 12, background: 'var(--surface-2,#faf6f3)', padding: 12, borderRadius: 8 }} dir="ltr">
            {JSON.stringify(importResult, null, 2)}
          </pre>
        )}
        <p className="muted" style={{ fontSize: 13 }}>برای پاک کردن داده دمو به داشبورد → منطقه خطر بروید.</p>
      </div>
    </div>
  );
}
