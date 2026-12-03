'use client';
/** Phase 3a: what the seller pays — % on item price (category tree, inherited values resolved) + fixed per-sub-order fees. */
import { useEffect, useState } from 'react';
import { vapi } from '@/lib/api';

export type RateNode = { id: number; name_fa: string; effective_bp: number; inherited: boolean };
export type RateCat = RateNode & { subcategories: RateNode[] };
export type Rates = {
  channel: string; default_bp: number; categories: RateCat[]; note_fa: string;
  service_fees: { platform_warehouse_toman: number; platform_fulfilment_toman: number; available: boolean; note_fa: string };
};

export const pct = (bp: number) => `${(bp / 100).toLocaleString('fa-IR', { maximumFractionDigits: 2 })}٪`;
export const COMMISSION_NOTE = 'کمیسیون فقط روی مبلغ کالا محاسبه می‌شود، نه هزینهٔ ارسال.';

export function useRates(channel = 'retail') {
  const [rates, setRates] = useState<Rates | null>(null);
  useEffect(() => { vapi<Rates>(`/commission-rates?channel=${channel}`).then(setRates).catch(() => setRates(null)); }, [channel]);
  return rates;
}

/** Effective % for a product by its subcategory (null subcategory → global default). */
export function rateForSub(rates: Rates | null, subId: number | null | undefined): { bp: number; path: string } | null {
  if (!rates) return null;
  if (subId) {
    for (const c of rates.categories) {
      const s = c.subcategories.find((x) => x.id === subId);
      if (s) return { bp: s.effective_bp, path: `${c.name_fa} › ${s.name_fa}` };
    }
  }
  return { bp: rates.default_bp, path: '' };
}

/** Round half up per line, like the server. */
export const commissionOf = (price: number, qty: number, bp: number) => Math.floor((price * qty * bp + 5000) / 10000);

export function feeForMode(rates: Rates | null, mode: string): number {
  if (!rates) return 0;
  if (mode === 'platform_fulfilment') return rates.service_fees.platform_fulfilment_toman;
  if (mode === 'platform_warehouse') return rates.service_fees.platform_warehouse_toman;
  return 0;
}
