'use client';

import Link from 'next/link';
import { useState } from 'react';
import { api, ensureAccessToken } from '@/lib/api';
import { formatToman, t } from '@/lib/i18n';
import { getGuestToken, guestHeaders, setGuestToken } from '@/lib/guest';
import { productHref } from '@/lib/productHref';
import { useToast } from '@/context/ToastContext';

export type HookahReadySet = {
  id: number;
  share_code: string;
  title_fa: string;
  price_snapshot_toman: number;
  slots: {
    slot: string;
    slot_label_fa: string;
    product_id: number;
    offer_id: number | null;
    qty: number;
    price_toman: number | null;
    in_stock: boolean;
    product: { id: number; name_fa: string; slug?: string | null; image_path?: string | null; is_active: boolean };
  }[];
};

type AddResult = {
  guest_token?: string;
  added_count: number;
  failed_count: number;
  results: { slot: string; product_id?: number; qty?: number; ok: boolean; detail?: unknown }[];
};

function detailText(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail === 'object') {
    const obj = detail as { message_fa?: string; detail?: string };
    return obj.message_fa || obj.detail || 'این قلم در حال حاضر به سبد اضافه نشد.';
  }
  return 'این قلم در حال حاضر به سبد اضافه نشد.';
}

export default function HookahReadySetsBlock({ sets }: { sets: HookahReadySet[] }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, AddResult>>({});

  if (!sets.length) return null;

  async function addSet(readySet: HookahReadySet) {
    setBusy(readySet.share_code);
    try {
      let result: AddResult;
      if (await ensureAccessToken()) {
        result = await api<AddResult>(`/orders/hookah-ready-sets/${encodeURIComponent(readySet.share_code)}/cart`, {
          method: 'POST', body: '{}',
        });
      } else {
        if (!getGuestToken()) {
          const cart = await api<{ guest_token: string }>('/orders/guest/cart', { method: 'POST', auth: false });
          setGuestToken(cart.guest_token);
        }
        result = await api<AddResult>(`/orders/guest/hookah-ready-sets/${encodeURIComponent(readySet.share_code)}/cart`, {
          method: 'POST', auth: false, headers: guestHeaders(), body: '{}',
        });
        if (result.guest_token) setGuestToken(result.guest_token);
      }
      setResults((current) => ({ ...current, [readySet.share_code]: result }));
      if (result.added_count > 0) {
        toast.push(result.failed_count ? 'بخشی از اقلام ست به سبد اضافه شد.' : 'همهٔ اقلام ست به سبد اضافه شدند.', 'ok');
      } else {
        toast.push('هیچ‌کدام از اقلام ست به سبد اضافه نشد.', 'danger');
      }
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="stack hookah-ready-sets" aria-labelledby="hookah-ready-sets-title">
      <h2 id="hookah-ready-sets-title" className="block-title">ست‌های آمادهٔ قلیان</h2>
      <ul className="kit-grid">
        {sets.map((readySet) => {
          const total = readySet.slots.reduce((sum, item) => sum + (item.price_toman == null ? 0 : item.price_toman * item.qty), 0);
          const pricedCount = readySet.slots.filter((item) => item.price_toman != null).length;
          const result = results[readySet.share_code];
          return (
            <li key={readySet.id} className="card stack kit-card ready-set-card">
              <h3>{readySet.title_fa}</h3>
              <ul className="kit-items ready-set-items">
                {readySet.slots.map((item, index) => {
                  const itemResult = result?.results.find((row) => row.slot === item.slot);
                  return (
                    <li key={`${readySet.id}-${item.slot}-${index}`} className="ready-set-line">
                      <span>
                        <span className="ready-set-slot">{item.slot_label_fa}: </span>
                        <Link href={productHref(item.product)}>{item.product.name_fa}</Link>
                        <span className="muted"> × {item.qty.toLocaleString('fa-IR')}</span>
                      </span>
                      <span className="ready-set-line-meta">
                        <span className="muted">{item.price_toman == null ? 'قیمت درج نشده' : `${formatToman(item.price_toman * item.qty)} ${t.shop.toman}`}</span>
                        {!item.in_stock && <span className="ready-set-unavailable">فعلاً ناموجود</span>}
                        {itemResult && <span className={itemResult.ok ? 'ready-set-success' : 'ready-set-unavailable'}>{itemResult.ok ? 'به سبد اضافه شد' : detailText(itemResult.detail)}</span>}
                      </span>
                    </li>
                  );
                })}
              </ul>
              <div className="row ready-set-cta">
                <strong>{pricedCount === readySet.slots.length ? `${formatToman(total)} ${t.shop.toman}` : 'قیمت کامل فعلاً در دسترس نیست'}</strong>
                <button type="button" className="btn sm" disabled={busy === readySet.share_code} onClick={() => addSet(readySet).catch((error) => toast.push(String(error?.message || error), 'danger'))}>
                  {busy === readySet.share_code ? 'در حال افزودن…' : 'افزودن ست به سبد'}
                </button>
              </div>
              {result && <p className="muted ready-set-summary" aria-live="polite">{result.added_count.toLocaleString('fa-IR')} قلم اضافه شد، {result.failed_count.toLocaleString('fa-IR')} قلم نیاز به بررسی دارد.</p>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
