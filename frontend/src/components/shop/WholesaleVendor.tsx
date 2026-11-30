'use client';

import { useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import Link from 'next/link';
import { api, loadAuth } from '@/lib/api';
import { changeBuyMode } from '@/lib/buyMode';
import { formatToman } from '@/lib/i18n';
import { ACCESS_LABEL, AccessItem, WholesaleConditions } from '@/components/account/WholesaleRequest';

export default function WholesaleVendor({ vendorId, onlyWholesale, inWholesale }: {
  vendorId: number; onlyWholesale: boolean; inWholesale: boolean;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [detail, setDetail] = useState<WholesaleConditions | null>(null);
  const [access, setAccess] = useState<AccessItem | null>(null);
  const [blocked, setBlocked] = useState(false);
  useEffect(() => {
    api<WholesaleConditions>(`/orders/wholesale/vendors/${vendorId}/conditions`, { auth: false })
      .then(setDetail).catch(() => {});
    if (loadAuth()) api<{ items: AccessItem[]; blocked_by_admin: boolean }>(`/orders/wholesale/access?vendor_ids=${vendorId}`)
      .then((result) => { setAccess(result.items[0] || null); setBlocked(result.blocked_by_admin); }).catch(() => {});
  }, [vendorId]);

  return <section className="card stack">
    {onlyWholesale && !inWholesale && <p>این فروشنده فقط عمده می‌فروشد (برای کسب‌وکارها).</p>}
    {detail?.min_order_toman != null && <p>حداقل خرید {formatToman(detail.min_order_toman)} تومان</p>}
    {blocked || detail?.suspended ? <p>{ACCESS_LABEL.suspended}</p> : access && <p>{ACCESS_LABEL[access.status]}</p>}
    {detail && !detail.suspended && !blocked && (!access || ['rejected', 'withdrawn'].includes(access.status)) &&
      <Link href={`/account/business?vendor=${vendorId}&next=${encodeURIComponent(pathname)}`} className="btn secondary">درخواست خرید عمده</Link>}
    {!inWholesale && <button className="btn" onClick={() => { changeBuyMode('wholesale'); router.refresh(); }}>دیدن کالاها در حالت عمده</button>}
  </section>;
}
