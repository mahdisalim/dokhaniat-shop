'use client';
import { useEffect, useState } from 'react';
import SellerReviews from '@/components/admin/SellerReviews';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { REVIEW_STATUS_FA, statusFa } from '@/lib/status';

type Review = { id: number; product_id: number; user_name: string; rating: number; body_fa: string; status: string };

export default function ReviewsPage() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [seller, setSeller] = useState(false);
  const [reviews, setReviews] = useState<Review[]>([]);

  async function refresh() {
    try { setReviews(await api<Review[]>('/catalog/admin/reviews')); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }

  useEffect(() => { if (ready) refresh(); }, [ready]); // eslint-disable-line

  async function moderate(id: number, status: string) {
    await api(`/catalog/admin/reviews/${id}?status=${status}`, { method: 'PATCH' });
    toast.push('ثبت شد', 'ok');
    await refresh();
  }

  if (!ready) return <p className="muted">…</p>;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>نظرات</h1>
      <div className="row" role="group" aria-label="نوع نظر">
        <button className="btn secondary" aria-pressed={!seller} onClick={() => setSeller(false)}>نظر دربارهٔ کالا</button>
        <button className="btn secondary" aria-pressed={seller} onClick={() => setSeller(true)}>نظر دربارهٔ فروشنده</button>
      </div>
      {seller ? <SellerReviews /> : <div className="stack">
        {reviews.map((r) => (
          <div key={r.id} className="card stack">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <strong>{r.user_name} — محصول #{r.product_id}</strong>
              <span className={`badge ${r.status === "approved" ? "ok" : r.status === "rejected" ? "muted" : "accent"}`}>{statusFa(REVIEW_STATUS_FA, r.status)}</span>
            </div>
            <div>{'★'.repeat(r.rating)} {r.body_fa}</div>
            <div className="row">
              <button type="button" className="btn sm" onClick={() => moderate(r.id, 'approved')}>تأیید</button>
              <button type="button" className="btn secondary sm" onClick={() => moderate(r.id, 'rejected')}>رد</button>
            </div>
          </div>
        ))}
        {!reviews.length && <p className="muted">نظری نیست</p>}
      </div>}
    </div>
  );
}
