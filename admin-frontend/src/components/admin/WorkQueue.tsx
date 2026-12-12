'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';

type StatusRow = { status: string };
type Task = { label: string; href: string; count?: () => Promise<number> };

const tasks: Task[] = [
  { label: 'فروشندگان در انتظار تأیید', href: '/vendors',
    count: () => api<StatusRow[]>('/vendor/admin/vendors').then((rows) => rows.filter((row) => row.status === 'submitted').length) },
  { label: 'درخواست کالای فروشندگان', href: '/vendor-requests',
    count: () => api<StatusRow[]>('/vendor/admin/product-requests').then((rows) => rows.filter((row) => row.status === 'pending').length) },
  { label: 'مرجوعی و اختلاف', href: '/hub#returns',
    count: () => api<{ count: number }>('/orders/admin/returns/referred-count').then(result => result.count) },
  { label: 'جمع‌آوری و مرکز ارسال', href: '/hub',
    count: () => api<{ counts: Record<string, number> }>('/orders/admin/hub/board')
      .then(({ counts }) => counts.awaiting + counts.receiving + counts.warehouse + counts.ready_to_ship) },
  { label: 'فروشندگان آمادهٔ واریز', href: '/finance/payouts',
    count: () => api<{ vendors: { payable: number }[]; rules: { min_payout_toman: number } }>('/payments/admin/finance/summary')
      .then(({ vendors, rules }) => vendors.filter((row) => row.payable > 0 && row.payable >= rules.min_payout_toman).length) },
  { label: 'تطبیق و مغایرت‌ها', href: '/payments/reconciliation',
    count: () => Promise.all([
      api<{ runs: { summary: { problems: number } }[] }>('/payments/admin/reconciliation?limit=1'),
      api<{ unread_ledger_alerts: number }>('/orders/admin/notifications?limit=1'),
    ]).then(([reconciliation, alerts]) => (reconciliation.runs[0]?.summary.problems || 0) + alerts.unread_ledger_alerts) },
  ...(FEATURES.wholesale ? [{ label: 'درخواست‌های عمدهٔ بی‌پاسخ', href: '/wholesale-buyers',
    count: () => api<unknown[]>('/orders/admin/wholesale/access?status=requested').then((rows) => rows.length) }] : []),
];

export default function WorkQueue({ pending }: { pending?: number }) {
  const [counts, setCounts] = useState<Record<string, number>>({});
  useEffect(() => {
    let current = true;
    for (const task of tasks) {
      task.count?.().then((count) => {
        if (current) setCounts((values) => ({ ...values, [task.href]: count }));
      }).catch(() => {});
    }
    return () => { current = false; };
  }, []);
  return <section className="stack" aria-labelledby="admin-work-queue">
    <h2 id="admin-work-queue">صف کار</h2>
    <div className="grid grid-3 admin-work-queue-grid">
      {!!pending && <Link href="/orders?status=pending" className="card stack">
        سفارش‌ها در انتظار پذیرش <strong>{pending.toLocaleString('fa-IR')}</strong>
      </Link>}
      {tasks.map(({ href, label }) => <Link className="card stack" href={href} key={href}>
        {label} {counts[href] != null && <strong>{counts[href].toLocaleString('fa-IR')}</strong>}
      </Link>)}
    </div>
  </section>;
}
