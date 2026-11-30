import statusMap from '../design/status.json' with { type: 'json' };

type StatusEntry = { customer: string; tone: string };
const statuses: Record<string, StatusEntry> = statusMap;

const aliases: Record<string, string> = {
  pending: 'new',
  processing: 'preparing',
  packing: 'preparing',
  completed: 'delivered',
  refunded: 'cancelled',
  failed: 'cancelled',
};

export function customerStatus(status: string, label?: string): StatusEntry {
  return statuses[aliases[status] || status] || {
    customer: label || 'وضعیت سفارش',
    tone: status.startsWith('return_') ? 'warn' : 'info',
  };
}

export function shipmentSummary(
  shipments: { status: string; status_fa?: string }[],
  orderStatus: string,
): StatusEntry {
  if (!shipments.length || orderStatus === 'pending_payment') return customerStatus(orderStatus);
  const group = new Map<string, { count: number; status: StatusEntry }>();
  for (const shipment of shipments) {
    const status = customerStatus(shipment.status, shipment.status_fa);
    const existing = group.get(status.customer);
    group.set(status.customer, { count: (existing?.count ?? 0) + 1, status });
  }
  if (shipments.length === 1) return [...group.values()][0].status;

  const fa = (count: number) => count.toLocaleString('fa-IR');
  const counts = [...group.values()].map(({ count, status }) => `${fa(count)} ${status.customer}`);
  return {
    customer: `${fa(shipments.length)} مرسوله: ${counts.join('، ')}`,
    tone: group.size === 1 ? [...group.values()][0].status.tone : 'info',
  };
}
