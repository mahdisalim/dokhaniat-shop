'use client';

import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { api, authFetch } from '@/lib/api';
import { useConfirm } from '@/context/ConfirmContext';
import { MoneyInput } from '@/components/ui/NumericInput';

type Holder = 'vendor' | 'creator';
type AdjustmentHolder = 'customer' | 'vendor' | 'creator';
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
type ManualAdjustment = {
  id: number; holder_type: AdjustmentHolder; holder_id: string; bucket: string; amount_toman: number;
  reason_fa: string; status: string; proposed_by: string; approved_by: string | null; txn_id: number | null;
  created_at: string | null;
};
type Overview = {
  balances_by_holder_type: Record<'customer' | 'vendor' | 'creator', Record<string, number>>;
  debt_by_holder_type_toman: Record<'vendor' | 'creator', number>;
  total_debt_toman: number;
  pending_gifts: { count: number; amount_toman: number };
  reconciliation: {
    status: 'balanced' | 'attention'; checked_at: string; discrepancy_count: number;
    discrepancies: { account_id: number; balance_toman: number; posted_total_toman: number; difference_toman: number }[];
  };
  vendor_reconciliation: {
    status: 'disabled' | 'unavailable' | 'balanced' | 'attention'; checked_at: string; vendor_count: number;
    discrepancy_count: number; warning_code: string | null;
    discrepancies: { vendor_id: number; payments_bucket: string; wallet_amount_toman: number;
      payments_amount_toman: number; difference_toman: number }[];
  };
  ledger_sync_failures: {
    count: number;
    items: { ref_key: string; source: string; attempts: number; last_error: string; last_attempt_at: string | null }[];
  };
};

const faNumber = (value: number) => Number(value || 0).toLocaleString('fa-IR');
const holderName = (value: Holder) => value === 'vendor' ? 'فروشنده' : 'تولیدکننده';
const holderTypeName = { customer: 'مشتری', vendor: 'فروشنده', creator: 'تولیدکننده' } as const;
const bucketName: Record<string, string> = {
  pending: 'در انتظار', available: 'قابل برداشت', reserved: 'رزروشده', paid: 'پرداخت‌شده',
  gift: 'هدیه', topup: 'شارژ', deposit: 'واریز', refund: 'بازپرداخت', in_payout: 'در حال تسویه',
};
const adjustmentBuckets: Record<AdjustmentHolder, { value: string; label: string }[]> = {
  customer: [{ value: 'topup', label: 'شارژ' }, { value: 'refund', label: 'بازپرداخت' }],
  vendor: [{ value: 'available', label: 'قابل برداشت' }, { value: 'deposit', label: 'واریز' }],
  creator: [{ value: 'available', label: 'قابل برداشت' }],
};
const statusName: Record<string, string> = {
  requested: 'در انتظار بررسی', approved: 'تأییدشده', rejected: 'ردشده', batched: 'در دستهٔ واریز',
  paid: 'واریزشده', failed: 'ناموفق', cancelled: 'لغوشده', expired: 'منقضی', draft: 'پیش‌نویس',
  exported: 'فایل دریافت‌شده', partially_paid: 'پرداخت بخشی از دسته',
};
const newIdempotencyKey = () => {
  const bytes = new Uint8Array(24);
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') crypto.getRandomValues(bytes);
  else bytes.forEach((_, index) => { bytes[index] = Math.floor(Math.random() * 256); });
  return Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('');
};

export default function WalletAdminClient() {
  const confirm = useConfirm();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [requested, setRequested] = useState<Withdrawal[]>([]);
  const [approved, setApproved] = useState<Withdrawal[]>([]);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [manualAdjustments, setManualAdjustments] = useState<ManualAdjustment[]>([]);
  const [adjustmentHolder, setAdjustmentHolder] = useState<AdjustmentHolder>('customer');
  const [adjustmentBucket, setAdjustmentBucket] = useState('topup');
  const [adjustmentHolderId, setAdjustmentHolderId] = useState('');
  const [adjustmentAmount, setAdjustmentAmount] = useState('');
  const [adjustmentReason, setAdjustmentReason] = useState('');
  const [adjustmentRejectReasons, setAdjustmentRejectReasons] = useState<Record<number, string>>({});
  const adjustmentIdempotency = useRef<{ fingerprint: string; key: string } | null>(null);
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
      const [overviewResult, requestedResult, approvedResult, batchResult, adjustmentResult] = await Promise.all([
        api<Overview>('/wallet/admin/overview'),
        api<{ withdrawals: Withdrawal[] }>('/wallet/admin/withdrawals?status=requested'),
        api<{ withdrawals: Withdrawal[] }>('/wallet/admin/withdrawals?status=approved'),
        api<{ batches: Batch[] }>('/wallet/admin/payout-batches'),
        api<{ adjustments: ManualAdjustment[] }>('/wallet/admin/manual-adjustments?status=proposed'),
      ]);
      setOverview(overviewResult);
      setRequested(requestedResult.withdrawals || []);
      setApproved(approvedResult.withdrawals || []);
      setBatches(batchResult.batches || []);
      setManualAdjustments(adjustmentResult.adjustments || []);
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

  function proposeManualAdjustment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const amount = Number(adjustmentAmount);
    if (!Number.isSafeInteger(amount) || amount === 0) {
      setError('مبلغ اصلاح باید عدد صحیح و غیرصفر باشد؛ برای کسر، عدد منفی وارد کنید.'); return;
    }
    if (adjustmentReason.trim().length < 5) { setError('برای اصلاح، دلیل مستند بنویسید.'); return; }
    const payload = { holder_type: adjustmentHolder, holder_id: adjustmentHolderId.trim(),
      bucket: adjustmentBucket, amount_toman: amount, reason_fa: adjustmentReason.trim() };
    const fingerprint = JSON.stringify(payload);
    if (!adjustmentIdempotency.current || adjustmentIdempotency.current.fingerprint !== fingerprint) {
      adjustmentIdempotency.current = { fingerprint, key: newIdempotencyKey() };
    }
    void act(async () => {
      const result = await api<ManualAdjustment>('/wallet/admin/manual-adjustments', {
        method: 'POST',
        headers: { 'Idempotency-Key': adjustmentIdempotency.current!.key },
        body: JSON.stringify(payload),
      });
      adjustmentIdempotency.current = null;
      setAdjustmentHolderId(''); setAdjustmentAmount(''); setAdjustmentReason('');
      return result;
    }, 'درخواست اصلاح ثبت شد و برای تأیید مدیر دوم در صف قرار گرفت.');
  }

  function decideManualAdjustment(row: ManualAdjustment, status: 'approved' | 'rejected') {
    const reason_fa = adjustmentRejectReasons[row.id] || '';
    if (status === 'rejected' && reason_fa.trim().length < 3) {
      setError('برای رد اصلاح، دلیل کوتاهی بنویسید.'); return;
    }
    void act(() => api(`/wallet/admin/manual-adjustments/${row.id}/decision`, {
      method: 'PUT', body: JSON.stringify({ status, reason_fa }),
    }), status === 'approved' ? 'اصلاح در دفتر ثبت شد.' : 'درخواست اصلاح رد شد.',
    detail?.id);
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

  async function cancelBatch(batch: Batch) {
    if (!(await confirm({ title: 'لغو دستهٔ پرداخت', message: `دستهٔ ${batch.id} لغو شود و رزروهای آن آزاد شوند؟`, danger: true, confirmLabel: 'لغو دسته' }))) return;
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

      {overview && <section className="card stack" aria-labelledby="wallet-overview-title">
        {(() => {
          const warningCount = overview.reconciliation.discrepancy_count
            + overview.vendor_reconciliation.discrepancy_count + overview.ledger_sync_failures.count
            + (overview.vendor_reconciliation.status === 'unavailable' ? 1 : 0);
          const needsAttention = warningCount > 0 || overview.vendor_reconciliation.status === 'unavailable';
          return <div className="section-head"><div><h2 id="wallet-overview-title">نمای کلی کیف‌ها و تطبیق</h2><p className="muted">وضعیت تطبیق هنگام بازشدن این گزارش دوباره محاسبه می‌شود.</p></div>
            <span className={`badge ${needsAttention ? 'error' : ''}`}>
              {needsAttention ? `نیازمند بررسی: ${faNumber(warningCount)} مورد` : 'دفتر متوازن'}
            </span>
          </div>;
        })()}
        <div className="row wrap">
          <div className="card"><strong>بدهی کل</strong><div>{faNumber(overview.total_debt_toman)} تومان</div></div>
          <div className="card"><strong>هدیه‌های در انتظار</strong><div>{faNumber(overview.pending_gifts.amount_toman)} تومان · {faNumber(overview.pending_gifts.count)} مورد</div></div>
          <span className="muted">آخرین بررسی: {new Date(overview.reconciliation.checked_at).toLocaleString('fa-IR-u-ca-persian', { timeZone: 'Asia/Tehran' })}</span>
        </div>
        {!!overview.reconciliation.discrepancies.length && <div className="notice error" role="alert">
          <strong>اختلاف‌های قابل نمایش</strong>
          <ul>{overview.reconciliation.discrepancies.map((item) => <li key={item.account_id}>
            حساب {faNumber(item.account_id)} · مانده {faNumber(item.balance_toman)} · جمع دفتر {faNumber(item.posted_total_toman)} · اختلاف {faNumber(item.difference_toman)} تومان
          </li>)}</ul>
          {overview.reconciliation.discrepancy_count > overview.reconciliation.discrepancies.length &&
            <p>فقط ۵۰ مورد نخست نمایش داده می‌شود؛ تعداد کل {faNumber(overview.reconciliation.discrepancy_count)} است.</p>}
        </div>}
        <div className={`notice ${overview.vendor_reconciliation.status === 'attention' || overview.vendor_reconciliation.status === 'unavailable' ? 'error' : ''}`} role={overview.vendor_reconciliation.status === 'attention' || overview.vendor_reconciliation.status === 'unavailable' ? 'alert' : 'status'}>
          <strong>تطبیق Wallet با دفتر Payments</strong>
          {overview.vendor_reconciliation.status === 'disabled' && <p>مقایسهٔ دفتر فروشندگان غیرفعال است.</p>}
          {overview.vendor_reconciliation.status === 'unavailable' && <p>دفتر Payments در دسترس نبود؛ مقایسه انجام نشد.</p>}
          {overview.vendor_reconciliation.status === 'balanced' && <p>موجودی‌های فروشندگان در {faNumber(overview.vendor_reconciliation.vendor_count)} فروشنده با دفتر Payments برابر است.</p>}
          {overview.vendor_reconciliation.status === 'attention' && <>
            <p>{faNumber(overview.vendor_reconciliation.discrepancy_count)} اختلاف در {faNumber(overview.vendor_reconciliation.vendor_count)} فروشنده پیدا شد. این گزارش فقط هشدار می‌دهد و موجودی‌ها را تغییر نمی‌دهد.</p>
            <p className="muted">مقایسه بر اساس سطل‌های pending، payable، in_payout و paid است؛ سطل paid با حساب clearing متناظر Wallet سنجیده می‌شود.</p>
            <ul>{overview.vendor_reconciliation.discrepancies.map((item) => <li key={`${item.vendor_id}-${item.payments_bucket}`}>
              فروشندهٔ {faNumber(item.vendor_id)} · {item.payments_bucket} · Wallet: {faNumber(item.wallet_amount_toman)} · Payments: {faNumber(item.payments_amount_toman)} · اختلاف: {faNumber(item.difference_toman)} تومان
            </li>)}</ul>
            {overview.vendor_reconciliation.discrepancy_count > overview.vendor_reconciliation.discrepancies.length &&
              <p>فقط ۵۰ مورد نخست نمایش داده می‌شود.</p>}
          </>}
        </div>
        {!!overview.ledger_sync_failures.count && <div className="notice error" role="alert">
          <strong>{faNumber(overview.ledger_sync_failures.count)} ردیف همگام‌سازی دفتر حل‌نشده مانده است.</strong>
          <ul>{overview.ledger_sync_failures.items.map((item) => <li key={item.ref_key}>
            {item.source} · {item.ref_key} · تلاش {faNumber(item.attempts)} بار · {item.last_error}
            {item.last_attempt_at && <span className="muted"> · آخرین تلاش: {new Date(item.last_attempt_at).toLocaleString('fa-IR-u-ca-persian', { timeZone: 'Asia/Tehran' })}</span>}
          </li>)}</ul>
          {overview.ledger_sync_failures.count > overview.ledger_sync_failures.items.length && <p>فقط ۵۰ ردیف آخر نمایش داده می‌شود.</p>}
        </div>}
        <div className="row wrap" role="list" aria-label="جمع موجودی بر اساس نوع دارنده و سطل">
          {(['customer', 'vendor', 'creator'] as const).map((holder) => <article className="card stack" key={holder} role="listitem">
            <strong>{holderTypeName[holder]}</strong>
            {Object.entries(overview.balances_by_holder_type[holder] || {}).map(([bucket, amount]) =>
              <span key={bucket}>{bucketName[bucket] || bucket}: {faNumber(amount)} تومان</span>)}
            {holder !== 'customer' && <span className="muted">بدهی: {faNumber(overview.debt_by_holder_type_toman[holder])} تومان</span>}
          </article>)}
        </div>
      </section>}

      <section className="card stack" aria-labelledby="wallet-manual-adjustment-title">
        <div><h2 id="wallet-manual-adjustment-title">اصلاح مستند موجودی</h2>
          <p className="muted">هر اصلاح ابتدا پیشنهاد می‌شود و مدیر دیگری باید آن را تأیید کند. سطل هدیه از این مسیر تغییر نمی‌کند.</p></div>
        <form className="row wrap" onSubmit={proposeManualAdjustment}>
          <label className="stack">نوع دارنده
            <select className="input" value={adjustmentHolder} onChange={(event) => {
              const next = event.target.value as AdjustmentHolder;
              setAdjustmentHolder(next); setAdjustmentBucket(adjustmentBuckets[next][0].value);
            }}>
              <option value="customer">مشتری</option><option value="vendor">فروشنده</option><option value="creator">تولیدکننده</option>
            </select>
          </label>
          <label className="stack">سطل
            <select className="input" value={adjustmentBucket} onChange={(event) => setAdjustmentBucket(event.target.value)}>
              {adjustmentBuckets[adjustmentHolder].map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          </label>
          <label className="stack">شناسهٔ دارنده
            <input className="input" value={adjustmentHolderId} onChange={(event) => setAdjustmentHolderId(event.target.value)} maxLength={128} required />
          </label>
          <label className="stack">مبلغ اصلاح به تومان، عدد منفی برای کسر
            <MoneyInput ariaLabel="مبلغ تعدیل کیف پول به تومان" inputMode="decimal" value={adjustmentAmount ? Number(adjustmentAmount) : null} onChange={(value) => setAdjustmentAmount(value === null ? '' : String(value))} required />
          </label>
          <label className="stack">دلیل مستند
            <input className="input" value={adjustmentReason} onChange={(event) => setAdjustmentReason(event.target.value)} minLength={5} maxLength={1000} required />
          </label>
          <button className="btn" disabled={busy}>ثبت برای بررسی</button>
        </form>
        <div className="stack">
          <h3>درخواست‌های در انتظار</h3>
          {!manualAdjustments.length ? <p className="muted">درخواست بازی وجود ندارد.</p> : manualAdjustments.map((row) => <article className="card stack" key={row.id}>
            <div className="row wrap"><strong>درخواست {faNumber(row.id)}</strong>
              <span>{holderTypeName[row.holder_type]} · {row.holder_id} · {bucketName[row.bucket] || row.bucket}</span>
              <b>{faNumber(row.amount_toman)} تومان</b><span>ثبت‌کننده: {row.proposed_by}</span></div>
            <p className="muted">{row.reason_fa}</p>
            <label className="stack">دلیل رد، در صورت رد
              <input className="input" value={adjustmentRejectReasons[row.id] || ''}
                onChange={(event) => setAdjustmentRejectReasons((current) => ({ ...current, [row.id]: event.target.value }))} maxLength={1000} />
            </label>
            <div className="row wrap">
              <button className="btn" disabled={busy} onClick={() => decideManualAdjustment(row, 'approved')}>تأیید و ثبت در دفتر</button>
              <button className="btn danger" disabled={busy} onClick={() => decideManualAdjustment(row, 'rejected')}>رد درخواست</button>
            </div>
          </article>)}
        </div>
      </section>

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
