'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api, ApiError, loadAuth } from '@/lib/api';
import { formatJalali, t } from '@/lib/i18n';
import { loginPath } from '@/lib/loginRequired';
import { useToast } from '@/context/ToastContext';

type Cat = { id: string; name_fa: string };
type Ticket = {
  id: number; subject: string; category: string; category_fa?: string; status: string;
  created_at?: string | null; updated_at?: string | null; message_count?: number; last_preview?: string;
};
type Detail = Ticket & { messages?: unknown[] };

const STATUS_FA: Record<string, string> = { open: 'باز', answered: 'پاسخ‌داده‌شده', closed: 'بسته' };

export default function TicketsPanel({ showList = true }: { showList?: boolean }) {
  const toast = useToast();
  const [authed, setAuthed] = useState(() => !!loadAuth());
  const [cats, setCats] = useState<Cat[]>([]);
  const [items, setItems] = useState<Ticket[]>([]);
  const [subject, setSubject] = useState('');
  const [category, setCategory] = useState('other');
  const [message, setMessage] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { setAuthed(!!loadAuth()); }, []);

  async function load() {
    try {
      const [c, list] = await Promise.all([
        api<Cat[]>('/orders/tickets/categories', { auth: false }),
        showList ? api<{ items: Ticket[] }>('/orders/tickets') : Promise.resolve({ items: [] as Ticket[] }),
      ]);
      setCats(c || []);
      setItems(list.items || []);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setAuthed(false);
    }
  }
  useEffect(() => { if (authed) { void load(); } }, [authed]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!authed) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.set('subject', subject.trim());
      fd.set('category', category);
      fd.set('message', message.trim());
      if (file) fd.set('attachment', file);
      const created = await api<Detail>('/orders/tickets', { method: 'POST', body: fd });
      toast.push('تیکت ثبت شد', 'ok');
      setSubject(''); setMessage(''); setFile(null);
      window.location.href = `/account/support/${created.id}`;
    } catch (err: unknown) {
      toast.push(err instanceof Error ? err.message : 'خطا در ثبت تیکت', 'danger');
    } finally { setBusy(false); }
  }

  if (!authed) {
    return (
      <section className="card stack" id="new-ticket">
        <h2 style={{ margin: 0 }}>{t.support.new_ticket}</h2>
        <p className="muted" style={{ margin: 0 }}>{t.support.ticket_login}</p>
        <Link className="btn" href={loginPath("/support/tickets/new", "ticket")}>ورود به حساب</Link>
      </section>
    );
  }

  return (
    <div className="stack">
      <section className="card stack" id="new-ticket">
        <h2 style={{ margin: 0 }}>{t.support.new_ticket}</h2>
        <form className="stack" onSubmit={submit}>
          <label className="label" htmlFor="tk-subject">{t.support.ticket_subject}</label>
          <input id="tk-subject" className="input" required maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} />
          <label className="label" htmlFor="tk-cat">{t.support.ticket_category}</label>
          <select id="tk-cat" className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
            {(cats.length ? cats : [{ id: 'other', name_fa: 'سایر' }]).map((c) => (
              <option key={c.id} value={c.id}>{c.name_fa}</option>
            ))}
          </select>
          <label className="label" htmlFor="tk-msg">{t.support.ticket_message}</label>
          <textarea id="tk-msg" className="input" required rows={5} maxLength={8000} value={message} onChange={(e) => setMessage(e.target.value)} />
          <label className="label" htmlFor="tk-file">{t.support.ticket_attachment}</label>
          <input id="tk-file" className="input" type="file" accept="image/*,.pdf,application/pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <button type="submit" className="btn" disabled={busy}>{busy ? 'در حال ارسال…' : t.support.ticket_send}</button>
        </form>
      </section>
      {!showList && (
        <p style={{ margin: 0 }}>
          <Link href="/account/support">{t.support.my_tickets}</Link>
        </p>
      )}
      {showList && <section className="stack">
        <h2 style={{ margin: 0 }}>{t.support.my_tickets}</h2>
        {items.length === 0 && <p className="muted">هنوز تیکتی ثبت نکرده‌اید.</p>}
        <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {items.map((it) => (
            <li key={it.id} className="card" style={{ padding: '0.75rem 1rem' }}>
              <Link href={`/account/support/${it.id}`} className="row" style={{ justifyContent: 'space-between', textDecoration: 'none', color: 'inherit', gap: 12 }}>
                <div>
                  <strong>#{it.id} — {it.subject}</strong>
                  <div className="muted" style={{ fontSize: 13 }}>{it.category_fa} {it.last_preview ? `— ${it.last_preview}` : ''}</div>
                </div>
                <div style={{ textAlign: 'end' }}>
                  <span className="badge">{STATUS_FA[it.status] || it.status}</span>
                  {it.updated_at && <div className="muted" style={{ fontSize: 12 }}>{formatJalali(it.updated_at)}</div>}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      </section>}
    </div>
  );
}
