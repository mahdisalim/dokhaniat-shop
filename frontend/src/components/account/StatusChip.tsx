export default function StatusChip({ status }: { status: { customer: string; tone: string } }) {
  return <span className="status-chip" data-tone={status.tone}>{status.customer}</span>;
}
