'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

type CatalogVendor = {
  id: number; is_platform_store: boolean; wholesale_enabled: boolean; wholesale_suspended: boolean;
  wholesale_suspended_reason: string | null; wholesale_buyers_count: number;
};

export default function PlatformStoreToggle({ catalogVendorId }: { catalogVendorId: number }) {
  const [vendor, setVendor] = useState<CatalogVendor | null>(null);
  const [reason, setReason] = useState('');
  const [wholesaleMessage, setWholesaleMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    api<CatalogVendor[]>('/catalog/admin/vendors')
      .then((vendors) => {
        if (active) setVendor(vendors.find((vendor) => vendor.id === catalogVendorId) ?? null);
      })
      .catch((error: Error) => { if (active) setMessage(error.message); });
    return () => { active = false; };
  }, [catalogVendorId]);

  async function update(isPlatformStore: boolean) {
    setBusy(true);
    setMessage('');
    try {
      const vendor = await api<CatalogVendor>(`/catalog/admin/vendors/${catalogVendorId}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_platform_store: isPlatformStore }),
      });
      setVendor(vendor);
      setMessage('ذخیره شد');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد');
    } finally {
      setBusy(false);
    }
  }

  async function changeSuspension(e: React.FormEvent) {
    e.preventDefault();
    if (!vendor || !reason.trim()) return;
    setBusy(true);
    setWholesaleMessage('');
    try {
      setVendor(await api<CatalogVendor>(`/catalog/admin/vendors/${catalogVendorId}/wholesale-suspension`, {
        method: 'PATCH', body: JSON.stringify({ suspended: !vendor.wholesale_suspended, reason }),
      }));
      setReason('');
      setWholesaleMessage('ذخیره شد');
    } catch (error) {
      setWholesaleMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد');
    } finally { setBusy(false); }
  }

  return (
    <section className="card rv-sec">
      <label className="row" style={{ gap: 8, minHeight: 44 }}>
        <input
          type="checkbox"
          checked={vendor?.is_platform_store === true}
          disabled={vendor === null || busy}
          onChange={(event) => void update(event.target.checked)}
          style={{ width: 20, height: 20 }}
        />
        فروشگاه خود پلتفرم
      </label>
      {message && <p role="status">{message}</p>}
      {vendor?.wholesale_enabled && <form className="stack" onSubmit={changeSuspension}>
        <h2>فروش عمده</h2>
        <p>خریداران عمدهٔ تأییدشده: {vendor.wholesale_buyers_count.toLocaleString('fa-IR')}</p>
        {vendor.wholesale_suspended && <p role="status">فروش عمده مسدود است. {vendor.wholesale_suspended_reason}</p>}
        <label className="stack">دلیل تغییر
          <textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} required />
        </label>
        <div><button className="btn secondary" type="submit" disabled={busy || !reason.trim()}>
          {vendor.wholesale_suspended ? 'رفع مسدودسازی فروش عمده' : 'مسدودسازی فروش عمده'}
        </button></div>
        {wholesaleMessage && <p role="status">{wholesaleMessage}</p>}
      </form>}
    </section>
  );
}
