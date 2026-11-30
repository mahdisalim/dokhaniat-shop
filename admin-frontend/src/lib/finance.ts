/** Phase 3b: seller ledger / payouts / refunds (payments service). */
export type Entry = {
  channel?: 'retail' | 'wholesale';
  id: number; order_id: number; vendor_order_id: number | null; return_id: number | null; party: 'vendor' | 'platform' | 'customer';
  vendor_id: number | null; kind: string; kind_fa: string; amount_toman: number; status: string; payable_at: string | null;
  payout_id: number | null; reference: string; note_fa: string; created_at: string | null;
};
export type Breakdown = { sales: number; commission: number; service_fees: number; shipping: number; refunds: number; adjustments: number };
export type PayoutItem = { id: number; vendor_id: number; vendor_name_fa: string; amount_toman: number; status: string; bank_reference: string; paid_at: string | null; breakdown: Breakdown };
export type Payout = { id: number; status: string; total_toman: number; items_count: number; created_by: string; note: string; exported_at: string | null; created_at: string | null; items?: PayoutItem[] };

export const STATUS_FA: Record<string, string> = {
  pending: 'در انتظار مهلت', payable: 'قابل تسویه', in_payout: 'در دستهٔ واریز', paid: 'پرداخت‌شده', void: 'باطل',
  booked: 'ثبت‌شده', refund_due: 'بازپرداخت معوق', refunded: 'بازپرداخت‌شده', draft: 'پیش‌نویس', cancelled: 'لغوشده',
};
export const PARTY_FA: Record<string, string> = { vendor: 'فروشنده', platform: 'فروشگاه', customer: 'مشتری' };
export const BREAK_FA: [keyof Breakdown, string][] = [
  ['sales', 'فروش کالا'], ['commission', 'کمیسیون'], ['service_fees', 'کارمزد ثابت خدمات'], ['shipping', 'هزینهٔ ارسال'],
  ['refunds', 'مرجوعی'], ['adjustments', 'اصلاحیه'],
];
export const fa = (n: number) => Number(n || 0).toLocaleString('fa-IR');
export const signedToman = (n: number) => `${n < 0 ? '−' : ''}${Math.abs(Number(n || 0)).toLocaleString('fa-IR')} تومان`;
export const badgeOf = (s: string) => (['paid', 'refunded', 'payable', 'booked'].includes(s) ? 'badge ok' : ['refund_due', 'cancelled', 'void'].includes(s) ? 'badge danger' : 'badge');
