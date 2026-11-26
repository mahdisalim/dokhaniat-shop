/** Call-for-price vs out-of-stock vs purchasable. */
import { stockView, type PublicStock } from '@/lib/stock';

export type Priced = PublicStock & { price_toman?: number | null; price_on_request?: boolean | null };

export type PurchaseMode = 'purchase' | 'call' | 'oos';

export function isPriceOnRequest(p: Priced | null | undefined): boolean {
  return Boolean(p && p.price_on_request);
}

export function purchaseMode(p: Priced | null | undefined): PurchaseMode {
  if (isPriceOnRequest(p)) return 'call';
  if (!stockView(p).inStock) return 'oos';
  return 'purchase';
}

export function canAddToCart(p: Priced | null | undefined): boolean {
  return purchaseMode(p) === 'purchase';
}
