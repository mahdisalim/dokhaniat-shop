export type SubOrder = {
  id: number; order_id: number; status: string; status_fa: string; payment_status: string; fulfillment_mode: string;
  fulfillment_fa: string; subtotal_toman: number; tracking_code: string | null; created_at: string | null; status_note?: string;
  items: { product_id: number; name_fa: string; sku: string; qty: number; unit_price_toman: number }[];
  ship_to?: { address: string; method: string };
};

/** Next lifecycle steps the vendor can take (orders validates again). */
export function nextActions(s: SubOrder): { status: string; label: string; danger?: boolean }[] {
  const st = s.status === 'pending' ? 'new' : s.status;
  const pickup = s.fulfillment_mode === 'in_person_pickup';
  const finish = pickup ? { status: 'ready_for_pickup', label: 'آماده تحویل حضوری' } : { status: 'shipped', label: 'ارسال شد' };
  switch (st) {
    case 'new':
      return [
        ...(s.payment_status === 'paid' ? [{ status: 'accepted', label: 'پذیرش سفارش' }] : []),
        { status: 'rejected', label: 'رد سفارش', danger: true },
      ];
    case 'accepted':
      return [{ status: 'preparing', label: 'در حال آماده‌سازی' }, finish, { status: 'cancelled', label: 'لغو', danger: true }];
    case 'preparing':
      return [finish, { status: 'cancelled', label: 'لغو', danger: true }];
    case 'shipped':
    case 'ready_for_pickup':
      return [{ status: 'delivered', label: 'تحویل شد' }];
    default:
      return [];
  }
}
