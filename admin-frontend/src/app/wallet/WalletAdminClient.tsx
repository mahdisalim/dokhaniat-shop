'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { api, authFetch } from '@/lib/api';

type Holder = 'vendor' | 'creator';
type Withdrawal = {
  id: number; holder_type: Holder; holder_id: string; amount_toman: number; available_toman: number;
  status: string; iban_masked: string; review_note: string; requested_by: string; created_at: string | null;
};
type Batch = {
  id: number; status: string; total_toman: number; items_count: number;
  created_by: string; approved_by: string | null; created_at: string | null;
};
type BatchItem = {
  id: number; withdrawal_id: number; holder_type: Holder; holder_id: string; amount_toman: number;
  status: string; bank_reference: string; failure_reason: string; paid_at: string | null; iban_masked: string;
};
type BatchDetail = Batch & { items: BatchItem[] };

const faNumber = (value: number) => Number(value || 0).toLocaleString('fa-IR');
const holderName = (value: Holder) => value === 'vendor' ? 'فروشنده' : 'کریتور';
const statusName: Record<string, string> = {
  requested: 'در انتظار بررسی', approved: 'تأییدشده', rejected: 'ردشده', batched: 'در دستهٔ واریز',
  paid: 'واریزشده', failed: 'ناموفق', cancelled: 'لغوشده', expired: 'منقضی', draft: 'پیش‌نویس',
  exported: 'فایل دریافت‌شده', partially_paid: 'پرداخت بخشی از دسته',
};

export default function WalletAdminClient() {
  const [requested, setRequested] = useState<Withdrawal[]>([]);
  const [approved, setApproved] = useState<Withdrawal[]>([]);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [detail, setDetail] = useState<BatchDetail | null>(null);
  const [resultValues, setResultValues] = useState<Record<number, { reference: string; reason: string }>>({});
  const [rejectReasons, setRejectReasons] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async (batchId?: number) => {
    setError('');
    try {
      const [requestedResult, approvedResult, batchResult] = await Promise.all([
        api<{ withdrawals: Withdrawal[] }>('/wallet/admin/withdrawals?status=requested'),
        api<{ withdrawals: Withdrawal[] }>('/wallet/admin/withdrawals?status=approved'),
        api<{ batches: Batch[] }>('/wallet/admin/payout-batches'),
      ]);
      setRequested(requestedResult.withdrawals || []);
      setApproved(approvedResult.withdrawals || []);
      setBatches(batchResult.batches || []);
      if (batchId) setDetail(await api<BatchDetail>(`/wallet/admin/payout-batches/${batchId}`));
      else if (detail?.id) setDetail(await api<BatchDetail>(`/wallet/admin/payout-batches/${detail.id}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'بارگذاری اطلاعات مالی انجام نشد.');
    }
  }, [detail?.id]);

  useEffect(() => { void load(); }, [load]);

  async function act(run: () => Promise<unknown>, success: string, batchId?: number) {
    setBusy(true); setError(''); setNotice('');
    try {
      await run();
      setNotice(success);
      await load(batchId);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'عملیات انجام نشد.');
    } finally { setBusy(false); }
  }

  function decide(row: Withdrawal, status: 'approved' | 'rejected') {
    const reason_fa = rejectReasons[row.id] || '';
    if (status === 'rejected' && reason_fa.trim().length < 3) {
      setError('برای رد درخواست، دلیل فارسی بنویسید.'); return;
    }
    void act(() => api(`/wallet/admin/withdrawals/${row.id}`, {
      method: 'PUT', body: JSON.stringify({ status, reason_fa }),
    }), status === 'approved' ? 'درخواست تأیید شد.' : 'درخواست رد و مبلغ آزاد شد.');
  }

  function makeBatch() {
    if (!selectedIds.length) { setError('ابتدا درخواست‌های تأییدشده را انتخاب کنید.'); return; }
    void act(() => api('/wallet/admin/payout-batches', {
      method: 'POST', body: JSON.stringify({ withdrawal_ids: selectedIds }),
    }), 'دستهٔ واریز ساخته شد.');
    setSelectedIds([]);
  }

  async function downloadCsv(batchId: number) {
    setBusy(true); setError('');
    try {
      const response = await authFetch(`/wallet/admin/payout-batches/${batchId}/csv`);
      if (!response.ok) throw new Error(`دریافت فایل انجام نشد (${response.status}).`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url; anchor.download = `wallet-payout-${batchId}.csv`; anchor.click();
      URL.revokeObjectURL(url);
      setNotice('فایل CSV آماده شد. بعد از واریز بانکی، نتیجهٔ هر ردیف را ثبت کنید.');
      await load(batchId);
    } catch (e) { setError(e instanceof Error ? e.message : 'دریافت فایل انجام نشد.'); }
    finally { setBusy(false); }
  }

  function resolveItem(item: BatchItem, status: 'paid' | 'failed') {
    const values = resultValues[item.id] || { reference: '', reason: '' };
    if (status === 'paid' && values.reference.trim().length < 3) { setError('برای ثبت واریز، شمارهٔ پیگیری بانک لازم است.'); return; }
    if (status === 'failed' && values.reason.trim().length < 3) { setError('برای برگشت وجه، دلیل فارسی لازم است.'); return; }
    void act(() => api(`/wallet/admin/payout-batches/${detail?.id}/items/${item.id}`, {
      method: 'PUT', body: JSON.stringify({ status, bank_reference: values.reference, reason_fa: values.reason }),
    }), status === 'paid' ? 'واریز ثبت شد.' : 'ردیف ناموفق شد و مبلغ آزاد شد.', detail?.id);
  }

  function cancelBatch(batch: Batch) {
    if (!window.confirm(`دستهٔ ${batch.id} لغو شود و رزروهای آن آزاد شوند؟`)) return;
    void act(() => api(`/wallet/admin/payout-batches/${batch.id}/cancel`, {
      method: 'POST', body: JSON.stringify({ reason_fa: 'لغو توسط اپراتور' }),
    }), 'دسته لغو و رزروها آزاد شدند.', batch.id);
  }

  return (
    <div className="admin-page stack" dir="rtl">
      <header className="page-head">
        <div><h1>کیف پول و برداشت‌ها</h1><p className="muted">بررسی درخواست‌ها، ساخت فایل و ثبت نتیجهٔ واریز دستی</p></div>
        <Link className="btn secondary sm" href="/finance">دفتر مالی قدیمی</Link>
      </header>

      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice success" role="status">{notice}</div>}

      <section className="card stack">
        <div className="section-head"><div><h2>درخواست‌های در انتظار بررسی</h2><p className="muted">شمارهٔ شبا در صف ماسک‌شده است؛ برداشت فقط از سطل قابل برداشت انجام می‌شود.</p></div><button className="btn secondary sm" disabled={busy} onClick={() => void load()}>به‌روزرسانی</button></div>
        {!requested.length ? <p className="muted">درخواستی برای بررسی وجود ندارد.</p> : requested.map((row) => (
          <article className="card stack" key={row.id}>
            <div className="row between wrap">
              <strong>{holderName(row.holder_type)} #{row.holder_id}</strong>
              <span>{faNumber(row.amount_toman)} تومان</span>
              <span className="muted">موجودی قابل برداشت: {faNumber(row.available_toman)} تومان</span>
              <span className="muted" dir="ltr">{row.iban_masked || 'شبای ماسک‌شده ثبت نشده'}</span>
              <span className="badge">{statusName[row.status] || row.status}</span>
            </div>
            <div className="row wrap">
              <button className="btn sm" disabled={busy} onClick={() => decide(row, 'approved')}>تأیید درخواست</button>
              <input className="input" aria-label={`دلیل رد درخواست ${row.id}`} placeholder="دلیل رد به فارسی" value={rejectReasons[row.id] || ''} onChange={(e) => setRejectReasons((v) => ({ ...v, [row.id]: e.target.value }))} />
              <button className="btn danger sm" disabled={busy} onClick={() => decide(row, 'rejected')}>رد و آزادسازی</button>
            </div>
          </article>
        ))}
      </section>

      <section className="card stack">
        <div className="section-head"><div><h2>درخواست‌های تأییدشده</h2><p className="muted">درخواست‌های انتخاب‌شده در یک دسته قرار می‌گیرند.</p></div><button className="btn sm" disabled={busy || !selectedIds.length} onClick={makeBatch}>ساخت دستهٔ واریز ({faNumber(selectedIds.length)})</button></div>
        {!approved.length ? <p className="muted">درخواست تأییدشده‌ای برای دسته‌بندی وجود ندارد.</p> : approved.map((row) => (
          <label className="row between wrap card" key={row.id}>
            <span className="row"><input type="checkbox" checked={selectedIds.includes(row.id)} onChange={(e) => setSelectedIds((ids) => e.target.checked ? [...ids, row.id] : ids.filter((id) => id !== row.id))} />
              <strong>{holderName(row.holder_type)} #{row.holder_id}</strong></span>
            <span>{faNumber(row.amount_toman)} تومان</span><span className="muted" dir="ltr">{row.iban_masked}</span>
          </label>
        ))}
      </section>

      <section className="card stack">
        <h2>دسته‌های واریز</h2>
        {!batches.length ? <p className="muted">دسته‌ای ساخته نشده است.</p> : batches.map((batch) => (
          <div className="row between wrap card" key={batch.id}>
            <button type="button" className="btn ghost sm" onClick={() => void load(batch.id)}>دستهٔ #{batch.id}</button>
            <span className="badge">{statusName[batch.status] || batch.status}</span>
            <span>{faNumber(batch.total_toman)} تومان، {faNumber(batch.items_count)} ردیف</span>
            <div className="row wrap">
              {batch.status === 'draft' && <button className="btn secondary sm" disabled={busy} onClick={() => void act(() => api(`/wallet/admin/payout-batches/${batch.id}/approve`, { method: 'PUT', body: JSON.stringify({ reason_fa: '' }) }), 'دسته تأیید شد.', batch.id)}>تأیید دسته</button>}
              {['draft', 'exported', 'partially_paid'].includes(batch.status) && <button className="btn secondary sm" disabled={busy} onClick={() => void downloadCsv(batch.id)}>دریافت CSV</button>}
              {batch.status === 'draft' && <button className="btn danger sm" disabled={busy} onClick={() => cancelBatch(batch)}>لغو دسته</button>}
            </div>
          </div>
        ))}
      </section>

      {detail && <section className="card stack">
        <div className="section-head"><div><h2>جزئیات دستهٔ #{detail.id}</h2><p className="muted">وضعیت: {statusName[detail.status] || detail.status} · سازنده: {detail.created_by} · تأییدکننده: {detail.approved_by || 'ثبت نشده'}</p></div><button className="btn ghost sm" onClick={() => setDetail(null)}>بستن</button></div>
        {detail.items.map((item) => {
          const value = resultValues[item.id] || { reference: '', reason: '' };
          return <article className="card stack" key={item.id}>
            <div className="row between wrap"><strong>{holderName(item.holder_type)} #{item.holder_id}</strong><span>{faNumber(item.amount_toman)} تومان</span><span className="muted" dir="ltr">{item.iban_masked}</span><span className="badge">{statusName[item.status] || item.status}</span></div>
            {item.status === 'pending' && <div className="row wrap">
              <input className="input" aria-label={`شماره پیگیری ردیف ${item.id}`} placeholder="شمارهٔ پیگیری بانک" value={value.reference} onChange={(e) => setResultValues((v) => ({ ...v, [item.id]: { ...value, reference: e.target.value } }))} />
              <button className="btn sm" disabled={busy} onClick={() => resolveItem(item, 'paid')}>ثبت واریز</button>
              <input className="input" aria-label={`دلیل ناموفق بودن ردیف ${item.id}`} placeholder="دلیل ناموفق بودن" value={value.reason} onChange={(e) => setResultValues((v) => ({ ...v, [item.id]: { ...value, reason: e.target.value } }))} />
              <button className="btn danger sm" disabled={busy} onClick={() => resolveItem(item, 'failed')}>ناموفق و آزادسازی</button>
            </div>}
            {item.failure_reason && <p className="muted">دلیل: {item.failure_reason}</p>}
          </article>;
        })}
      </section>}
    </div>
  );
}
