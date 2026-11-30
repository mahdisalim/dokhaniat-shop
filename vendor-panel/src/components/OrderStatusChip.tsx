import statusMap from '@/design/status.json';

const entries: Record<string, { seller: string; tone: string }> = statusMap;

export default function OrderStatusChip({ status, label }: { status: string; label: string }) {
  const entry = entries[status === 'pending' ? 'new' : status];
  return <span className="status-chip" data-tone={entry?.tone ?? 'info'}>{entry?.seller ?? label}</span>;
}
