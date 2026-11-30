'use client';

import Link from 'next/link';
import { useRef, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';

export type RatingVendor = {
  id: number; slug: string; name_fa: string; rating_is_new?: boolean; rating_score?: number | null;
  rating_on_time_pct?: number | null; sales_n_bucket?: number; active_since?: string | null;
};
type Score = { distribution?: number[]; stars_bayes?: number; reviews_n?: number; on_time_pct?: number; cancel_pct?: number; return_pct?: number; window_days?: number };
type Review = { id: number; stars: number; comment: string; display_name: string; channel: string };
const number = (value: number, precision = 0) => value.toLocaleString('fa-IR', { minimumFractionDigits: precision, maximumFractionDigits: precision });

export default function SellerRating({ vendor }: { vendor: RatingVendor }) {
  const panel = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<Score | null>(null);
  const [reviews, setReviews] = useState<Review[] | null>(null);
  const [error, setError] = useState('');
  const isNew = vendor.rating_is_new !== false || vendor.rating_score == null;
  const score = vendor.rating_score ?? 0;
  const onTime = vendor.rating_on_time_pct;
  const label = isNew ? 'فروشندهٔ جدید' : `★ ${number(score, 1)} از ۵${onTime == null ? '' : ` · ${number(onTime)}٪ ارسال به‌موقع`}`;

  function load() {
    setError('');
    Promise.all([
      api<Score>(`/orders/public/vendors/${vendor.id}/score`, { auth: false }),
      api<Review[]>(`/orders/public/vendors/${vendor.id}/reviews?limit=5`, { auth: false }),
    ]).then(([score, reviews]) => { setDetail(score); setReviews(reviews); })
      .catch((err: Error) => setError(err.message));
  }

  return <>
    <button type="button" className="btn ghost sm"
      aria-label={`${label}، دیدن سابقهٔ ${vendor.name_fa}`}
      onClick={() => { panel.current?.showModal(); if (!detail) load(); }}>{label}</button>
    <dialog ref={panel} className="card wholesale-request-dialog" aria-label="سابقهٔ فروشنده">
      <div className="stack">
        <h2>{vendor.name_fa}</h2>
        <p>{label}</p>
        {vendor.active_since && <p>فعال از {formatJalali(vendor.active_since)}</p>}
        {!!vendor.sales_n_bucket && <p>بیش از {number(vendor.sales_n_bucket)} فروش موفق</p>}
        {error && <p role="alert">{error} <button type="button" className="btn secondary" onClick={load}>تلاش دوباره</button></p>}
        {!detail && !error && <div className="skeleton" style={{ height: 110 }} />}
        {!isNew && detail && <dl className="stack">
          {detail.stars_bayes != null && <div><dt>رضایت خریداران</dt><dd>★ {number(detail.stars_bayes, 1)} ({number(detail.reviews_n || 0)} نظر)</dd></div>}
          {([['ارسال به‌موقع', detail.on_time_pct], ['لغو توسط فروشنده', detail.cancel_pct],
            ['مرجوعی به‌خاطر فروشنده', detail.return_pct]] as const).map(([name, value]) => <div key={name}>
            <dt>{name}</dt><dd>{value == null ? '—' : `${number(value)}٪`}</dd>
          </div>)}
        </dl>}
        {detail?.distribution && <section aria-label="توزیع امتیاز خریداران">
          {detail.distribution.map((count, i) => <div key={i} className="row">
            <span>{number(i + 1)} ستاره</span><meter aria-label={`${number(i + 1)} ستاره`} min={0}
              max={Math.max(1, ...detail.distribution!)} value={count} /><span>{number(count)} نظر</span>
          </div>)}
        </section>}
        {detail?.window_days && <small>{detail.window_days === 365 ? 'بر اساس ۱۲ ماه اخیر' : 'بر اساس ۹۰ روز اخیر'}</small>}
        {reviews?.length === 0 && <p>هنوز نظری ثبت نشده</p>}
        {reviews?.map((review) => <article className="card stack" key={review.id}>
          <div className="row"><strong>{review.display_name}</strong><span>★ {number(review.stars)} از ۵</span>
            {review.channel === 'wholesale' && <span className="badge">خریدار عمده</span>}</div>
          <p>{review.comment}</p>
        </article>)}
        <Link href={`/vendors/${vendor.slug}`} className="btn secondary" onClick={() => panel.current?.close()}>صفحهٔ کامل فروشنده</Link>
        <button type="button" className="btn ghost" onClick={() => panel.current?.close()}>بستن</button>
      </div>
    </dialog>
  </>;
}
