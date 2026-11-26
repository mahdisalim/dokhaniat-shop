'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';

type Message = {
  id: number; author_role: string; body: string;
  attachment_path?: string | null; attachment_name?: string | null; created_at?: string | null;
};
type Detail = { id: number; subject: string; category_fa?: string; status: string; user_id?: number; messages: Message[] };
const STATUS_FA: Record<string, string> = { open: 'باز', answered: 'پاسخ‌داده‌شده', closed: 'بسته' };

export default function AdminTicketDetailPage() {
  const { ready } = useRequireAdmin();
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const [tkt, setTkt] = useState<Detail | null>(null);
  const [message, setMessage] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [status, setStatus] = useState('answered');
  const [busy, setBusy] = useState(false);

  async function load() {
    const r = await api<Detail>(`/orders/admin/tickets/${id}`);
    setTkt(r);
    setStatus(r.status === 'closed' ? 'closed' : 'answered');
  }
  useEffect(() => { if (ready) { void load().catch((e) => toast.push(String(e.message || e), 'danger')); } }, [ready, id]);

  async function reply(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const fd = new FormData();
      fd.set('message', message.trim());
      fd.set('status', status);
      if (file) fd.set('attachment', file);
      const next = await api<Detail>(`/orders/admin/tickets/${id}/replies`, { method: 'POST', body: fd });
      setTkt(next);
      setMessage('');
      setFile(null);
      toast.push('پاسخ ثبت شد', 'ok');
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : 'خطا', 'danger');
    } finally { setBusy(false); }
  }

  async function setOnly(next: string) {
    try {
      const r = await api<Detail>(`/orders/admin/tickets/${id}`, { method: 'PATCH', body: JSON.stringify({ status: next }) });
      setTkt(r);
      toast.push('وضعیت به‌روز شد', 'ok');
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : 'خطا', 'danger');
    }
  }

  if (!ready || !tkt) return null;
  return (
    <div className="stack">
      <Link href="/tickets">← صندوق تیکت‌ها</Link>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>#{tkt.id} — {tkt.subject}</h1>
        <span className="badge">{STATUS_FA[tkt.status] || tkt.status}</span>
      </div>
      <div className="muted">{tkt.category_fa} {tkt.user_id ? `— کاربر #${tkt.user_id}` : ''}</div>
      <ol className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {(tkt.messages || []).map((m) => (
          <li key={m.id} className="card stack" style={{ background: m.author_role === 'admin' ? 'rgba(166, 119, 48,.05)' : undefined }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <strong>{m.author_role === 'admin' ? 'پشتیبان' : 'مشتری'}</strong>
              {m.created_at && <span className="muted" style={{ fontSize: 12 }}>{formatJalali(m.created_at)}</span>}
            </div>
            <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{m.body}</p>
            {m.attachment_path && <a href={m.attachment_path} target="_blank" rel="noreferrer">پیوست{m.attachment_name ? `: ${m.attachment_name}` : ''}</a>}
          </li>
        ))}
      </ol>
      <form className="card stack" onSubmit={reply}>
        <label className="label" htmlFor="adm-reply">پاسخ</label>
        <textarea id="adm-reply" className="input" required rows={5} value={message} onChange={(e) => setMessage(e.target.value)} />
        <input className="input" type="file" accept="image/*,.pdf,application/pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        <label className="label" htmlFor="adm-st">پس از ارسال، وضعیت</label>
        <select id="adm-st" className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="answered">پاسخ‌داده‌شده</option>
          <option value="open">باز</option>
          <option value="closed">بسته</option>
        </select>
        <div className="row">
          <button type="submit" className="btn" disabled={busy}>{busy ? 'در حال ارسال…' : 'ارسال پاسخ'}</button>
          {tkt.status !== 'closed' && <button type="button" className="btn secondary" onClick={() => setOnly('closed')}>بستن تیکت</button>}
          {tkt.status === 'closed' && <button type="button" className="btn secondary" onClick={() => setOnly('open')}>بازگشایی</button>}
        </div>
      </form>
    </div>
  );
}
