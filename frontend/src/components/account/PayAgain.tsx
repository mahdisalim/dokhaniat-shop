'use client';
/** Phase 3a: unpaid order → "pay" button with a live deadline; after the deadline the order is cancelled automatically. */
import { useEffect, useState } from 'react';
import Link from 'next/link';

type O = { id: number; status: string; paid_at?: string | null; payment_expires_at?: string | null; quote_id?: number | null };

const fa = (n: number) => n.toLocaleString('fa-IR', { minimumIntegerDigits: 2, useGrouping: false });

export function isUnpaid(o: O) {
  return !o.paid_at && ['pending', 'pending_payment'].includes(o.status);
}

export function useCountdown(iso?: string | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!iso) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [iso]);
  if (!iso) return null;
  const left = Math.max(0, Math.floor((new Date(iso).getTime() - now) / 1000));
  return left;
}

export function formatLeft(s: number) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${fa(h)}:${fa(m)}:${fa(sec)}` : `${fa(m)}:${fa(sec)}`;
}

export default function PayAgain({ order, compact = false }: { order: O; compact?: boolean }) {
  const left = useCountdown(order.payment_expires_at);
  if (!isUnpaid(order)) return null;
  const expired = left !== null && left <= 0;
  if (expired) {
    return <div className="pay-again expired" role="status">مهلت پرداخت این سفارش تمام شده است و به‌زودی لغو می‌شود. برای خرید، سفارش را دوباره ثبت کنید.</div>;
  }
  return (
    <div className={`pay-again${compact ? ' compact' : ''}`}>
      <div>
        <strong>در انتظار پرداخت</strong>
        {left !== null && (
          <span className="muted"> · مهلت پرداخت: <time dir="ltr" aria-live={left < 60 ? 'polite' : 'off'}>{formatLeft(left)}</time></span>
        )}
      </div>
      <Link className="btn sm" href={`/payment?order_id=${order.id}`}>پرداخت سفارش</Link>
    </div>
  );
}
