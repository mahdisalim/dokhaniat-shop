'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

type Review = { stars: number; comment: string };
const notes = 'ممنون! نظر متنی شما بعد از بررسی نمایش داده می‌شود.';

export default function SellerReviewForm({ orderId, shipmentId, sellerName }: {
  orderId: number; shipmentId: number; sellerName: string;
}) {
  const path = `/orders/orders/${orderId}/vendor-orders/${shipmentId}/review`;
  const [review, setReview] = useState<Review | null>(null);
  const [canReview, setCanReview] = useState(false);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    api<{ vendor_order_id: number }[]>('/orders/me/reviews/pending')
      .then((entries) => setCanReview(entries.some((entry) => entry.vendor_order_id === shipmentId))).catch(() => {});
    api<Review | null>(path).then((existing) => {
      if (existing) { setReview(existing); setComment(existing.comment); }
    }).catch(() => {});
  }, [path, shipmentId]);

  async function submit(stars: number, text: string) {
    setBusy(true);
    setError('');
    try {
      const result = await api<Review>(path, { method: review ? 'PATCH' : 'POST',
        body: JSON.stringify({ stars, comment: text }) });
      setReview(result);
      setStatus(notes);
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  if (!canReview && !review) return null;
  return <section className="card stack">
    <h2>به {sellerName} چه نمره‌ای می‌دهید؟</h2>
    <div className="row" role="group" aria-label="امتیاز فروشنده">
      {[1, 2, 3, 4, 5].map((stars) => <button type="button" className="chip" key={stars} disabled={busy}
        aria-pressed={review?.stars === stars} aria-label={`${stars.toLocaleString('fa-IR')} ستاره`}
        onClick={() => void submit(stars, comment)}>{stars.toLocaleString('fa-IR')} ★</button>)}
    </div>
    {review && <form className="stack" onSubmit={(event) => { event.preventDefault(); void submit(review.stars, comment); }}>
      <label className="stack">نظر دربارهٔ فروشنده (اختیاری)
        <textarea className="input" maxLength={300} value={comment} onChange={(event) => setComment(event.target.value)} />
      </label>
      <button className="btn secondary" disabled={busy}>ذخیرهٔ نظر</button>
    </form>}
    {status && <p role="status">{status}</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
