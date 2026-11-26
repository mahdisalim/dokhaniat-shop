export type QuoteLine = {
  id: number; kind: string; product_id?: number | null; sku: string; name_fa: string;
  unit_price_toman: number; qty: number; discount_kind: string; discount_value: number;
  discount_toman: number; line_total_toman: number; note: string; sort_order: number;
};
export type Quote = {
  id: number; quote_number: string; version: number; consultation_id: number; user_id: number;
  status: string; status_fa: string;
  sent_at?: string | null; valid_until?: string | null; accepted_at?: string | null;
  seconds_remaining?: number | null;
  manual_discount_kind: string; manual_discount_value: number; manual_discount_reason: string;
  discount_code?: string | null; discount_code_amount: number;
  change_request_note?: string; renewal_requested_at?: string | null;
  converted_order_id?: number | null;
  reserve_inventory?: boolean;
  inventory_hold_state?: string;
  inventory_hold_until?: string | null;
  stock_warning?: boolean;
  stock_warnings?: { product_id: number; qty: number; available?: number; name_fa?: string }[];
  subtotal_toman: number; manual_discount_toman: number; discount_code_toman: number; total_toman: number;
  lines: QuoteLine[];
  consultation?: { id: number; contact_name: string; phone: string; email: string; note_fa: string; project_type?: string } | null;
};

export function formatRemain(sec: number | null | undefined): string {
  if (sec == null || sec < 0) return '';
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const parts: string[] = [];
  if (d) parts.push(`${d} روز`);
  if (h) parts.push(`${h} ساعت`);
  parts.push(`${m} دقیقه`);
  return parts.join(' و ');
}
