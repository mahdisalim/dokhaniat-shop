'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

/** Phase 2b: the platform decides which vendors may use "platform fulfilment" (collect → hub → one parcel). */
export default function FulfilmentToggle({ catalogVendorId }: { catalogVendorId: number }) {
  const [on, setOn] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  useEffect(() => {
    api<{ id: number; platform_fulfilment_allowed?: boolean }[]>('/catalog/admin/vendors')
      .then((rows) => setOn(!!rows.find((r) => r.id === catalogVendorId)?.platform_fulfilment_allowed)).catch(() => setOn(null));
  }, [catalogVendorId]);
  async function toggle() {
    if (on === null) return;
    setBusy(true); setMsg('');
    try {
      await api(`/catalog/admin/vendors/${catalogVendorId}`, { method: 'PATCH', body: JSON.stringify({ platform_fulfilment_allowed: !on }) });
      setOn(!on);
      setMsg(!on ? 'فعال شد؛ فروشنده می‌تواند این روش را در «روش‌های ارسال» انتخاب کند.' : 'غیرفعال شد؛ این روش از پیشنهادهای فروشنده حذف شد.');
    } catch (e: any) { setMsg(String(e.message || e)); } finally { setBusy(false); }
  }
  if (on === null) return null;
  return (
    <section className="card rv-sec" aria-labelledby="pf-h">
      <h2 id="pf-h">ارسال یکجا توسط فروشگاه</h2>
      <p className="muted" style={{ margin: 0 }}>اگر فعال باشد، فروشنده می‌تواند کالا را به مأمور فروشگاه تحویل دهد تا همراه بقیهٔ سفارش مشتری یکجا ارسال شود.</p>
      <label className="row" style={{ gap: 8, minHeight: 44 }}>
        <input type="checkbox" checked={on} disabled={busy} onChange={toggle} style={{ width: 20, height: 20 }} />
        {on ? 'فعال' : 'غیرفعال'}
      </label>
      {msg ? <p role="status" style={{ margin: 0 }}>{msg}</p> : null}
    </section>
  );
}
