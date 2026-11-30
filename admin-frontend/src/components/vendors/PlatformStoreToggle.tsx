'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

type CatalogVendor = { id: number; is_platform_store: boolean };

export default function PlatformStoreToggle({ catalogVendorId }: { catalogVendorId: number }) {
  const [checked, setChecked] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    api<CatalogVendor[]>('/catalog/admin/vendors')
      .then((vendors) => {
        if (active) setChecked(vendors.find((vendor) => vendor.id === catalogVendorId)?.is_platform_store ?? null);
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
      setChecked(vendor.is_platform_store);
      setMessage('ذخیره شد');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'ذخیره انجام نشد');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card rv-sec">
      <label className="row" style={{ gap: 8, minHeight: 44 }}>
        <input
          type="checkbox"
          checked={checked === true}
          disabled={checked === null || busy}
          onChange={(event) => void update(event.target.checked)}
          style={{ width: 20, height: 20 }}
        />
        فروشگاه خود پلتفرم
      </label>
      {message && <p role="status">{message}</p>}
    </section>
  );
}
