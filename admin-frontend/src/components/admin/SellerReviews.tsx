'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

type Review = { id: number; display_name: string; vendor_id: number; stars: number; comment: string; flag_reason?: string };
type Action = 'approve-comment' | 'reject-comment' | 'exclude' | 'include';

function ReviewRow({ review, refresh }: { review: Review; refresh: () => void }) {
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function act(action: Action) {
    setBusy(true);
    setError('');
    try {
      await api(`/orders/admin/seller-reviews/${review.id}/${action}`, {
        method: 'POST', body: JSON.stringify({ reason: reason.trim() || null }),
      });
      setReason('');
      refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  return <article className="card stack">
    <strong>{review.display_name} · فروشنده {review.vendor_id.toLocaleString('fa-IR')} · ★ {review.stars.toLocaleString('fa-IR')} از ۵</strong>
    {review.comment && <p>{review.comment}</p>}
    {review.flag_reason && <p>دلیل گزارش {review.flag_reason}</p>}
    <label className="stack">دلیل تصمیم <input className="input" maxLength={500} value={reason}
      onChange={(event) => setReason(event.target.value)} /></label>
    <div className="row">
      <button className="btn" disabled={busy || !review.comment} onClick={() => void act('approve-comment')}>تأیید متن</button>
      <button className="btn secondary" disabled={busy || !reason.trim()} onClick={() => void act('reject-comment')}>رد متن</button>
      <button className="btn danger" disabled={busy || !reason.trim()} onClick={() => void act('exclude')}>کنار گذاشتن از امتیاز</button>
      <button className="btn ghost" disabled={busy || !reason.trim()} onClick={() => void act('include')}>محاسبه در امتیاز</button>
    </div>
    {error && <p role="alert">{error}</p>}
  </article>;
}

export default function SellerReviews() {
  const [status, setStatus] = useState('pending');
  const [rows, setRows] = useState<Review[] | null>(null);
  const [error, setError] = useState('');
  function load() {
    setError('');
    api<Review[]>(`/orders/admin/seller-reviews?status=${status}`).then(setRows)
      .catch((err: Error) => setError(err.message));
  }
  useEffect(load, [status]);
  return <section className="stack" aria-label="نظر دربارهٔ فروشنده">
    <label className="row">وضعیت <select className="input" value={status} onChange={(event) => setStatus(event.target.value)}>
      <option value="pending">در انتظار بررسی</option><option value="held">نیازمند بررسی</option>
      <option value="flagged">گزارش‌شده</option><option value="excluded">خارج از محاسبه</option>
      <option value="approved">تأییدشده</option>
    </select></label>
    {error && <div role="alert">{error} <button className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {!rows && !error && <div className="card skeleton" style={{ height: 110 }} />}
    {rows?.length === 0 && <p>هنوز نظری ثبت نشده</p>}
    {rows?.map((review) => <ReviewRow key={review.id} review={review} refresh={load} />)}
  </section>;
}
