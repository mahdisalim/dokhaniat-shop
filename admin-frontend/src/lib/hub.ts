// Phase 2b fulfilment hub + returns (orders service, admin only).
export type Sla = { kind: string; label_fa: string; due_at: string; breached: boolean } | null;
export type Brief = {
  id: number; order_id: number; vendor_id: number; vendor_name_fa: string; status: string; status_fa: string;
  fulfillment_mode: string; fulfillment_mode_fa?: string; payment_status: string; subtotal_toman: number;
  items: { name_fa: string; qty: number }[]; sla: Sla; handover_due_at?: string | null; liability_leg?: string;
  status_note?: string; at_hub_at?: string | null; in_collection?: boolean;
  collection?: { id: number; status: string; scheduled_for: string | null; result: string } | null;
  shipment?: { id: number; status: string; tracking_code?: string | null } | null;
};
export type Collection = { id: number; vendor_id: number; vendor_name_fa: string; status: string; scheduled_for: string | null; courier: string; note: string;
  picked_up_at: string | null; items: { vendor_order_id: number; result: string; note: string }[] };
export type Shipment = { id: number; order_id: number; status: string; status_fa: string; carrier: string; carrier_fa: string; tracking_code: string | null;
  tracking_url: string; shipping_toman: number; partial: boolean; note: string; created_at: string | null; suborders?: Brief[] };
export type Board = {
  awaiting_collection: { vendor_id: number; vendor_name_fa: string; suborders: Brief[] }[];
  collections: Collection[]; receiving: Brief[]; warehouse: Brief[];
  consolidation: { order_id: number; address: string; suborders: Brief[]; ready: boolean; partial_allowed: boolean; hours_waited: number; max_wait_hours: number }[];
  shipments: Shipment[]; carriers: { code: string; label_fa: string }[];
  counts: { awaiting: number; receiving: number; warehouse: number; ready_to_ship: number; sla_breached: number };
};
export type AdminReturn = {
  id: number; order_id: number; vendor_order_id: number; vendor_id: number; vendor_name_fa: string; status: string; status_fa: string;
  reason_code: string; reason_fa: string; reason_text: string; opened: boolean; decider: string; resolution: string | null;
  return_tracking: string | null; at_fault: string | null; at_fault_fa: string; cost_bearer_fa: string; refund_toman: number;
  refund_status: string | null; refund_reference: string | null; decision_note: string | null; escalated: boolean; created_at: string | null;
  items: { name_fa: string; qty: number; unit_price_toman: number }[]; platform_can_decide?: boolean;
  history?: { to_fa: string; actor: string; note: string; created_at: string | null }[];
};
export const LIABILITY_FA: Record<string, string> = { vendor: 'فروشنده', platform: 'فروشگاه', customer: 'مشتری' };
