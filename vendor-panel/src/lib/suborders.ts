export type SubOrder = {
  channel?: 'retail' | 'wholesale';
  id: number; order_id: number; status: string; status_fa: string; payment_status: string; fulfillment_mode: string;
  fulfillment_fa: string; subtotal_toman: number; tracking_code: string | null; created_at: string | null; status_note?: string;
  items: { product_id: number; name_fa: string; sku: string; qty: number; unit_price_toman: number; pack_unit?: string; units_per_pack?: number; commission_rate_bp?: number; commission_toman?: number }[];
  // Phase 3a: snapshot at checkout (commission on item price only; fixed platform fee per sub-order)
  commission_toman?: number; service_fee_toman?: number;
  ship_to?: { address: string; method: string; name?: string; phone?: string; province?: string; city?: string; line1?: string; postal_code?: string };
  // Phase 2b (from the orders snapshot)
  shipping_toman?: number;
  delivery?: { label_fa?: string; description_fa?: string; terms_fa?: string; eta_days_min?: number | null; eta_days_max?: number | null; pickup?: { address: string; hours_fa?: string } | null; fee_toman?: number | null;
    method_name_fa?: string; weight_grams?: number | null };
  sla?: { kind: string; label_fa: string; due_at: string; breached: boolean } | null;
  timeline?: { status: string; label_fa: string }[];
  collection?: { id: number; status: string; scheduled_for: string | null; courier: string; result: string; note: string } | null;
  handover?: { checked?: boolean; visible_defect_note?: string } | null;
  liability_leg?: string; carrier?: string; carrier_fa?: string; tracking_url?: string; platform_mode?: boolean;
  delivered_at?: string | null;
};

export const LIABILITY_FA: Record<string, string> = { vendor: 'شما (فروشنده)', platform: 'فروشگاه', customer: 'مشتری (تحویل شده)' };

/** Next lifecycle steps the vendor can take per delivery mode (orders validates again). */
export function nextActions(s: SubOrder): { status: string; label: string; danger?: boolean }[] {
  const st = s.status === 'pending' ? 'new' : s.status;
  const mode = s.fulfillment_mode === 'vendor_shipping' ? 'vendor_direct' : s.fulfillment_mode === 'platform_shipping' ? 'platform_fulfilment' : s.fulfillment_mode;
  const cancel = { status: 'cancelled', label: 'لغو', danger: true };
  const finish = mode === 'in_person_pickup' ? { status: 'ready_for_pickup', label: 'آماده تحویل حضوری' }
    : mode === 'platform_fulfilment' ? { status: 'awaiting_collection', label: 'آماده تحویل به مأمور فروشگاه' }
      : { status: 'shipped', label: 'ارسال شد' };
  switch (st) {
    case 'new':
      return [
        ...(s.payment_status === 'paid' ? [{ status: 'accepted', label: 'پذیرش سفارش' }] : []),
        { status: 'rejected', label: 'رد سفارش', danger: true },
      ];
    case 'accepted':
      return [{ status: 'preparing', label: 'در حال آماده‌سازی' }, finish, cancel];
    case 'preparing':
      return [finish, cancel];
    case 'shipped':
      return mode === 'vendor_direct' ? [{ status: 'delivered', label: 'تحویل شد' }] : [];
    case 'ready_for_pickup':
      return [{ status: 'delivered', label: 'تحویل به مشتری انجام شد' }, cancel];
    case 'handover_failed':
      return [{ status: 'awaiting_collection', label: 'دوباره آماده تحویل به مأمور' }, cancel];
    default:
      return [];
  }
}

export function flowOf(s: SubOrder): { k: string; label: string; state: string }[] {
  const cur = s.status === 'pending' ? 'new' : s.status;
  if (['rejected', 'cancelled', 'hub_rejected'].includes(cur)) return [{ k: cur, label: s.status_fa, state: 'current' }];
  const path = s.timeline?.length ? s.timeline : [{ status: 'new', label_fa: 'جدید' }, { status: 'accepted', label_fa: 'پذیرفته' }, { status: cur, label_fa: s.status_fa }];
  let idx = path.findIndex((t) => t.status === cur);
  if (idx < 0 && (cur === 'preparing' || cur === 'collected' || cur === 'handover_failed')) idx = Math.max(0, path.findIndex((t) => t.status === 'accepted'));
  return path.map((t, i) => ({ k: t.status, label: t.label_fa, state: i < idx ? 'done' : i === idx ? (cur === 'delivered' ? 'done' : 'current') : '' }));
}
