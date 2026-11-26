'use client';
import { BRAND } from '@/lib/brand';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { api, ApiError } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

type Message = {
  id: number; author_role: string; body: string;
  attachment_path?: string | null; attachment_name?: string | null; created_at?: string | null;
};
type Detail = { id: number; subject: string; category_fa?: string; status: string; messages: Message[] };
const STATUS_FA: Record<string, string> = { open: 'باز', answered: 'پاسخ‌داده‌شده', closed: 'بسته' };

export default function TicketThreadPage() {
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const [tkt, setTkt] = useState<Detail | null>(null);
  const [message, setMessage] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try { setTkt(await api<Detail>(`/orders/tickets/${id}`)); }
    catch (e) { if (e instanceof ApiError) toast.push(e.message, 'danger'); }
  }
  useEffect(() => { void load(); }, [id]);

  async function reply(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const fd = new FormData();
      fd.set('message', message.trim());
      if (file) fd.set('attachment', file);
      const next = await api<Detail>(`/orders/tickets/${id}/replies`, { method: 'POST', body: fd });
      setTkt(next);
      setMessage('');
      setFile(null);
      toast.push('پیام ارسال شد', 'ok');
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : 'خطا در ارسال', 'danger');
    } finally { setBusy(false); }
  }

  if (!tkt) return <p className="muted">در حال بارگذاری…</p>;

  return (
    <div className="stack fade-up">
      <Link href="/account/support" className="muted">← تیکت‌های من</Link>
      <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
        <h1 style={{ margin: 0 }}>#{tkt.id} — {tkt.subject}</h1>
        <span className="badge">{STATUS_FA[tkt.status] || tkt.status}</span>
      </div>
      {tkt.category_fa && <div className="muted">{tkt.category_fa}</div>}
      <ol className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {(tkt.messages || []).map((m) => (
          <li key={m.id} className="card stack" style={{ background: m.author_role === 'admin' ? 'rgba(166, 119, 48,.05)' : undefined }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <strong>{m.author_role === 'admin' ? `پشتیبانی ${BRAND.name}` : 'شما'}</strong>
              {m.created_at && <span className="muted" style={{ fontSize: 12 }}>{formatJalali(m.created_at)}</span>}
            </div>
            <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{m.body}</p>
            {m.attachment_path && (
              <a href={m.attachment_path} target="_blank" rel="noreferrer">پیوست{m.attachment_name ? `: ${m.attachment_name}` : ''}</a>
            )}
          </li>
        ))}
      </ol>
      {tkt.status === 'closed' ? (
        <p className="muted">این تیکت بسته شده است.</p>
      ) : (
        <form className="card stack" onSubmit={reply}>
          <label className="label" htmlFor="reply">پاسخ شما</label>
          <textarea id="reply" className="input" required rows={4} value={message} onChange={(e) => setMessage(e.target.value)} />
          <input className="input" type="file" accept="image/*,.pdf,application/pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <button type="submit" className="btn" disabled={busy}>{busy ? 'در حال ارسال…' : 'ارسال پاسخ'}</button>
        </form>
      )}
    </div>
  );
}
