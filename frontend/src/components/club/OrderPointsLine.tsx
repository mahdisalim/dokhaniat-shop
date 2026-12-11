'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';

type OrderPoints = {
  enabled: boolean;
  points_earned?: number;
  pending_points?: number;
  spent_points?: number;
  state?: string;
  finalize_at?: string | null;
};

export default function OrderPointsLine({ orderId }: { orderId: number }) {
  const [data, setData] = useState<OrderPoints | null>(null);

  useEffect(() => {
    if (!FEATURES.club) return;
    let active = true;
    api<OrderPoints>(`/club/me/orders/${orderId}`)
      .then((result) => { if (active && result.enabled) setData(result); })
      .catch(() => { /* club details are optional */ });
    return () => { active = false; };
  }, [orderId]);

  if (!FEATURES.club || !data?.enabled) return null;
  const earned = Math.max(0, Number(data.points_earned || 0));
  const pending = Math.max(0, Number(data.pending_points || 0));
  const spent = Math.max(0, Number(data.spent_points || 0));
  if (!earned && !pending && !spent && data.state !== 'reversed') return null;

  return <p className="muted" style={{ margin: 0 }}>
    <strong>امتیاز این سفارش:</strong>{' '}
    {data.state === 'reversed' && !earned && !pending ? 'امتیاز پس از لغو یا مرجوعی برگشت خورد.' : null}
    {earned > 0 ? `کسب‌شده ${earned.toLocaleString('fa-IR')}` : null}
    {pending > 0 ? `${earned > 0 ? ' · ' : ''}در انتظار ${pending.toLocaleString('fa-IR')}${data.finalize_at ? ` تا ${new Date(data.finalize_at).toLocaleDateString('fa-IR')}` : ''}` : null}
    {spent > 0 ? `${earned > 0 || pending > 0 ? ' · ' : ''}از امتیاز همین سفارش خرج‌شده ${spent.toLocaleString('fa-IR')}` : null}
    {' امتیاز'}
  </p>;
}
