// Phase 2b: delivery modes, fulfilment and returns (shared by checkout, order page and product page).
import { formatToman } from '@/lib/i18n';

export type Pickup = { address: string; hours_fa?: string; map_url?: string; city?: string };
export type WeightBand = { max_grams: number | null; fee_toman: number };
export type DeliveryOption = {
  /** Phase 2b.1: vendor_direct comes as one option per seller shipping method, key = `vendor_direct:<id>` */
  key?: string; method_id?: string; method_name_fa?: string; pricing?: 'flat' | 'weight'; coverage?: string;
  origin_city?: string; weight_grams?: number | null; bands?: WeightBand[];
  mode: string; label_fa: string; available: boolean; reason_fa?: string; fee_toman: number | null;
  eta_days_min?: number | null; eta_days_max?: number | null; handling_days?: number | null;
  description_fa?: string; terms_fa?: string; pickup?: Pickup | null; platform?: boolean; free_over_toman?: number | null;
};
export type DeliveryGroup = {
  vendor_id: number; vendor_name_fa: string; items: { product_id: number; name_fa: string; qty: number }[];
  subtotal_toman: number; options: DeliveryOption[]; chosen: string | null; weight_grams?: number | null;
};
export const optKey = (o: DeliveryOption) => o.key || o.mode;
export type ShipMethod = { code: string; label_fa: string; fee_toman: number; free_over_toman: number | null; note_fa?: string };
export type DeliveryBreakdown = {
  items_total_toman: number; discount_toman: number; shipping_toman: number; platform_shipping_toman: number;
  vendor_shipping_toman: number; shipping_method?: string | null; shipping_label_fa: string; vat_percent: number; vat_toman: number; total_toman: number;
};
export type DeliveryOptions = {
  groups: DeliveryGroup[];
  platform_parcel: { needed: boolean; vendors?: string[]; fee_toman?: number | null; methods?: ShipMethod[] };
  breakdown: DeliveryBreakdown | null;
  club?: { enabled?: boolean; member?: boolean; member_discount_toman?: number; platform_shipping_discount_toman?: number;
    points_estimate?: number;
    discount_selection_reason?: string; unavailable?: boolean };
  unavailable?: string[];
};

export const MODE_FA: Record<string, string> = {
  vendor_direct: 'ارسال توسط فروشنده',
  in_person_pickup: 'تحویل حضوری',
  platform_warehouse: 'ارسال از انبار فروشگاه',
  platform_fulfilment: 'ارسال یکجا توسط فروشگاه',
  // legacy names (older orders)
  vendor_shipping: 'ارسال توسط فروشنده',
  platform_shipping: 'ارسال توسط فروشگاه',
};

const fa = (n: number) => n.toLocaleString('fa-IR');

export function etaText(min?: number | null, max?: number | null): string {
  if (min == null && max == null) return '';
  if (min != null && max != null && max !== min) return `تحویل ${fa(min)} تا ${fa(max)} روز کاری`;
  const d = (min ?? max) as number;
  return d === 0 ? 'تحویل همان روز' : `تحویل حدود ${fa(d)} روز کاری`;
}

type PublicShippingMethod = {
  pricing: 'flat' | 'weight'; flat_toman?: number | null; bands?: WeightBand[];
  free_over_toman?: number | null; eta_days_min?: number | null; eta_days_max?: number | null;
};
export type SellerDelivery = { vendor_direct?: { methods?: PublicShippingMethod[] } };

/** Lowest advertised rate for this offer. Checkout prices the actual parcel and destination. */
export function offerDeliveryText(modes: string[], delivery?: SellerDelivery): string {
  let cheapest: { method: PublicShippingMethod; fee: number } | undefined;
  if (modes.includes('vendor_direct')) {
    for (const method of delivery?.vendor_direct?.methods || []) {
      const rates = method.pricing === 'weight' ? (method.bands || []).map(band => band.fee_toman) : [method.flat_toman];
      for (const fee of rates) {
        if (typeof fee === 'number' && (!cheapest || fee < cheapest.fee)) cheapest = { method, fee };
      }
    }
  }
  if (!cheapest) return modes.map(mode => MODE_FA[mode] || mode).join(' · ');
  const { method, fee } = cheapest;
  const price = fee === 0 && method.pricing === 'flat' ? 'ارسال رایگان' : `ارسال از ${formatToman(fee)} تومان`;
  const threshold = method.free_over_toman ? `رایگان بالای ${formatToman(method.free_over_toman)} تومان` : '';
  return [price, etaText(method.eta_days_min, method.eta_days_max), threshold].filter(Boolean).join(' · ');
}

export const gramsText = (g: number) => (g >= 1000 ? `${(g / 1000).toLocaleString('fa-IR', { maximumFractionDigits: 2 })} کیلوگرم` : `${fa(g)} گرم`);

/** "تا ۱ کیلوگرم ۴۵٬۰۰۰ · ۱ تا ۳ کیلوگرم ۷۰٬۰۰۰ · بیشتر از ۳ کیلوگرم ۱۲۰٬۰۰۰" */
export function bandsText(bands: WeightBand[] = []): string {
  let prev = 0;
  return bands.map((b) => {
    const r = b.max_grams == null ? (prev ? `بیشتر از ${gramsText(prev)}` : 'هر وزنی') : prev ? `${gramsText(prev)} تا ${gramsText(b.max_grams)}` : `تا ${gramsText(b.max_grams)}`;
    prev = b.max_grams ?? prev;
    return `${r}: ${b.fee_toman ? formatToman(b.fee_toman) + ' تومان' : 'رایگان'}`;
  }).join(' · ');
}

export function feeText(o: DeliveryOption): string {
  if (o.platform) return 'با هزینهٔ ارسال یکجای سفارش';
  if (o.mode === 'in_person_pickup') return 'رایگان';
  if (o.fee_toman == null) return '—';
  return o.fee_toman === 0 ? 'رایگان' : `${formatToman(o.fee_toman)} تومان`;
}

export type Fulfilment = {
  mode: string; mode_fa: string; status: string; status_fa: string;
  timeline: { status: string; label_fa: string }[];
  delivery?: { label_fa?: string; description_fa?: string; terms_fa?: string; pickup?: Pickup | null; eta_days_min?: number | null; eta_days_max?: number | null; fee_toman?: number | null;
    method_name_fa?: string; weight_grams?: number | null };
  shipping_method?: { id: string; name_fa: string } | null;
  shipment?: { id: number; status: string; status_fa?: string; carrier_fa?: string; tracking_code?: string | null; tracking_url?: string | null } | null;
  tracking_code?: string | null; carrier_fa?: string; tracking_url?: string | null;
  eta_days_min?: number | null; eta_days_max?: number | null; delivered_at?: string | null;
  handover?: { checked?: boolean; visible_defect_note?: string } | null;
};
export type SubOrderDelivery = {
  id: number; vendor_id: number; vendor_name_fa?: string; fulfillment_mode: string; fulfillment_mode_fa?: string;
  shipping_toman?: number; status_note?: string; platform_mode?: boolean;
} & Omit<Fulfilment, 'mode' | 'mode_fa'>;
export type OrderDelivery = { order_id: number; platform_shipping_toman: number; suborders: SubOrderDelivery[] };

export type ReturnReason = { code: string; label_fa: string; sealed_only?: boolean };
export type EligibleSub = {
  vendor_order_id: number; vendor_name_fa: string; fulfillment_mode: string; eligible: boolean; reason_fa: string;
  window_until: string | null; reasons: ReturnReason[]; pickup_visible_rule: boolean; decider: string;
  items: { order_item_id: number; name_fa: string; qty: number; returnable_qty: number }[];
};
export type Eligibility = { window_days: number; suborders: EligibleSub[]; policy_fa: string };
export type ReturnHist = { from_status: string; to_status: string; to_fa: string; actor: string; note: string; created_at: string | null };
export type ReturnRequest = {
  id: number; order_id: number; vendor_order_id: number; vendor_id: number; vendor_name_fa?: string;
  status: string; status_fa: string; reason_code: string; reason_fa: string; reason_text: string; opened: boolean;
  decider: string; resolution: string | null; return_tracking: string | null; at_fault: string | null; at_fault_fa: string;
  cost_bearer: string | null; cost_bearer_fa: string; refund_toman: number; refund_status: string | null; refund_reference: string | null;
  decision_note: string | null; escalated: boolean; created_at: string | null; updated_at: string | null; version: number;
  items: { order_item_id: number; name_fa: string; qty: number; unit_price_toman: number }[];
  history?: ReturnHist[];
};

export function timelineState(timeline: { status: string }[], status: string): ('done' | 'current' | 'idle')[] {
  const s = status === 'pending' ? 'new' : status;
  const idx = timeline.findIndex((t) => t.status === s);
  return timeline.map((_, i) => (idx < 0 ? 'idle' : i < idx ? 'done' : i === idx ? (s === 'delivered' ? 'done' : 'current') : 'idle'));
}
