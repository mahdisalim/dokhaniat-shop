import { toFaDigits } from '@/lib/display';

export type PublicStock = {
  stock_status?: 'in_stock' | 'low' | 'out' | string | null;
  remaining?: number | null;
  stock?: number | null;
};

export type StockView = {
  status: 'in_stock' | 'low' | 'out';
  remaining: number | null;
  label: string;
  className: 'ok' | 'low' | 'out';
  inStock: boolean;
};

export function stockView(p: PublicStock | null | undefined): StockView {
  const raw = p?.stock_status;
  let status: StockView['status'];
  let remaining: number | null = p?.remaining == null ? null : Number(p.remaining);
  if (raw === 'out' || raw === 'low' || raw === 'in_stock') {
    status = raw;
  } else if (remaining != null && Number.isFinite(remaining)) {
    status = remaining <= 0 ? 'out' : 'low';
  } else if (p?.stock != null && Number.isFinite(Number(p.stock))) {
    const n = Number(p.stock);
    status = n <= 0 ? 'out' : 'in_stock';
    remaining = null;
  } else {
    status = 'out';
  }
  if (status === 'out') remaining = 0;
  if (status === 'in_stock') remaining = null;
  const label =
    status === 'out'
      ? 'ناموجود'
      : status === 'low'
        ? `فقط ${toFaDigits(remaining ?? 0)} عدد باقی مانده`
        : 'موجود';
  return {
    status,
    remaining,
    label,
    className: status === 'out' ? 'out' : status === 'low' ? 'low' : 'ok',
    inStock: status !== 'out',
  };
}

export function offerAvailability(p: PublicStock | null | undefined): string {
  const s = stockView(p).status;
  if (s === 'out') return 'https://schema.org/OutOfStock';
  if (s === 'low') return 'https://schema.org/LimitedAvailability';
  return 'https://schema.org/InStock';
}
