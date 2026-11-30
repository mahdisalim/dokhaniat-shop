'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import { Loading } from '@/components/States';

type Metrics = { stars_bayes?: number; on_time_pct?: number; cancel_pct?: number; return_pct?: number };
type Score = Metrics & { score?: number; is_new: boolean; delivered_lifetime?: number; minimum_orders: number;
  history: { day: string; score: number | null }[]; by_channel?: Record<string, Metrics> };
type Review = { id: number; display_name: string; stars: number; comment: string; flag_reason?: string };

export default function SellerScorePage() {
  const { profile } = useVendor({ needApproved: true });
  const [score, setScore] = useState<Score | null>(null);
  const [reviews, setReviews] = useState<Review[] | null>(null);
  const [channel, setChannel] = useState('');
  const [error, setError] = useState('');
  const [flagging, setFlagging] = useState<number | null>(null);
  const [reason, setReason] = useState('');
  const [status, setStatus] = useState('');

  function load() {
    setError('');
    Promise.all([vapi<Score>('/me/score/details'), vapi<Review[]>('/me/reviews')])
      .then(([score, reviews]) => { setScore(score); setReviews(reviews); })
      .catch((err: Error) => setError(err.message));
  }
  useEffect(() => { if (profile?.status === 'approved') load(); }, [profile?.status]);

  async function report(id: number) {
    try {
      await vapi(`/me/reviews/${id}/flag`, { method: 'POST', body: JSON.stringify({ reason: reason.trim() }) });
      setFlagging(null); setReason(''); setStatus('گزارش ثبت شد'); load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (!profile || (!score && !error)) return <Loading />;
  const metrics = channel ? score?.by_channel?.[channel] : score;
  return <div className="stack">
    <Link href="/onboarding">فروشگاه من</Link>
    <h1>امتیاز و نظرها</h1>
    {error && <div role="alert">{error} <button type="button" className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {score?.score != null ? <section className="card stack">
      <h2>امتیاز شما ★ {score.score.toLocaleString('fa-IR', { minimumFractionDigits: 1 })}</h2>
      {score.is_new && <p>بعد از {score.minimum_orders.toLocaleString('fa-IR')} سفارش تحویل‌شده امتیاز شما به خریداران نمایش داده می‌شود
        ({(score.delivered_lifetime || 0).toLocaleString('fa-IR')} از {score.minimum_orders.toLocaleString('fa-IR')}).</p>}
      <label className="row">کانال فروش
        <select className="input" value={channel} onChange={(event) => setChannel(event.target.value)}>
          <option value="">همه</option><option value="retail">خرده</option><option value="wholesale">عمده</option>
        </select>
      </label>
      <dl>
        <div><dt>رضایت خریداران</dt><dd>{metrics?.stars_bayes?.toLocaleString('fa-IR', { maximumFractionDigits: 1 }) || '—'}</dd></div>
        {([['ارسال به‌موقع', metrics?.on_time_pct], ['لغو توسط فروشنده', metrics?.cancel_pct], ['مرجوعی به‌خاطر فروشنده', metrics?.return_pct]] as const)
          .map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value == null ? '—' : `${value.toLocaleString('fa-IR')}٪`}</dd></div>)}
      </dl>
      {!!score.history.length && <details>
        <summary>روند ۹۰ روز گذشته</summary>
        <ul>{score.history.map((entry) => <li key={entry.day}>
          {new Date(entry.day + 'T12:00:00Z').toLocaleDateString('fa-IR')} · {entry.score?.toLocaleString('fa-IR') ?? '—'}
        </li>)}</ul>
      </details>}
    </section> : <p>هنوز داده‌ای برای امتیاز نیست</p>}
    <section className="stack">
      <h2>نظر خریداران</h2>
      {reviews?.length === 0 && <p>هنوز نظری ثبت نشده</p>}
      {reviews?.map((row) => <article className="card stack" key={row.id}>
        <strong>{row.display_name} · ★ {row.stars.toLocaleString('fa-IR')} از ۵</strong>
        {row.comment && <p>{row.comment}</p>}
        {row.flag_reason ? <p>گزارش شده</p> : <button className="btn secondary" onClick={() => setFlagging(row.id)}>گزارش</button>}
        {flagging === row.id && <form className="stack" onSubmit={(event) => { event.preventDefault(); void report(row.id); }}>
          <label className="stack">دلیل گزارش <textarea className="input" value={reason} maxLength={500}
            onChange={(event) => setReason(event.target.value)} required /></label>
          <button type="submit" className="btn" disabled={!reason.trim()}>ثبت گزارش</button>
        </form>}
      </article>)}
      {status && <p role="status">{status}</p>}
    </section>
  </div>;
}
