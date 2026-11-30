'use client';
import { bk } from '@/lib/brand';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

type Note = {
  id: number; kind: string; title: string; body: string;
  entity_type: string; entity_id: number | null;
  created_at?: string | null; read: boolean;
};
type Payload = { items: Note[]; unread_count: number; pending_acceptance: number };

const MUTE_KEY = bk('admin_notify_mute');
const POLL_MS = 12000;

const QUEUES: Record<string, { label: string; href: string }> = {
  order: { label: 'سفارش و ارسال', href: '/orders' },
  quote: { label: 'پیش‌فاکتورها', href: '/quotes' },
  ticket: { label: 'پشتیبانی', href: '/tickets' },
  consultation: { label: 'مشاوره و همکاری', href: '/consultations' },
};

function playBeep() {
  try {
    const AC = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new AC();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.value = 880;
    gain.gain.value = 0.06;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.16);
    ctx.resume().catch(() => undefined);
  } catch {
    /* autoplay may be blocked — ignore */
  }
}

export default function NotificationBell() {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [muted, setMuted] = useState(false);
  const [data, setData] = useState<Payload>({ items: [], unread_count: 0, pending_acceptance: 0 });
  const seenRef = useRef<Set<number>>(new Set());
  const primed = useRef(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    try { setMuted(localStorage.getItem(MUTE_KEY) === '1'); } catch { /* ignore */ }
  }, []);

  const load = useCallback(async (announce: boolean) => {
    try {
      const next = await api<Payload>('/orders/admin/notifications');
      if (announce && primed.current) {
        const fresh = next.items.filter((n) => !n.read && !seenRef.current.has(n.id));
        if (fresh.length) {
          const first = fresh[0];
          toast.push(first.title || 'اعلان جدید', 'ok');
          if (!muted) playBeep();
        }
      }
      seenRef.current = new Set(next.items.map((n) => n.id));
      primed.current = true;
      setData(next);
    } catch {
      /* poll quietly */
    }
  }, [muted, toast]);

  useEffect(() => {
    load(false);
    // Poll only while the tab is visible (#37); catch up as soon as it is shown again.
    const t = setInterval(() => { if (!document.hidden) load(true); }, POLL_MS);
    const onVis = () => { if (!document.hidden) load(true); };
    document.addEventListener('visibilitychange', onVis);
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', onVis); };
  }, [load]);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  function toggleMute() {
    const next = !muted;
    setMuted(next);
    try { localStorage.setItem(MUTE_KEY, next ? '1' : '0'); } catch { /* ignore */ }
  }

  async function markOne(n: Note) {
    if (!n.read) {
      await api(`/orders/admin/notifications/${n.id}/read`, { method: 'POST' }).catch(() => undefined);
      setData((d) => ({
        ...d,
        unread_count: Math.max(0, d.unread_count - 1),
        items: d.items.map((x) => x.id === n.id ? { ...x, read: true } : x),
      }));
    }
    setOpen(false);
  }

  async function markAll() {
    await api('/orders/admin/notifications/read-all', { method: 'POST' }).catch(() => undefined);
    setData((d) => ({ ...d, unread_count: 0, items: d.items.map((x) => ({ ...x, read: true })) }));
  }

  const unread = data.unread_count;
  const grouped = new Map<string, Note[]>();
  for (const note of data.items.slice(0, 20)) {
    const key = note.entity_type;
    const items = grouped.get(key) || [];
    items.push(note);
    grouped.set(key, items);
  }

  return (
    <div className="admin-bell-wrap" ref={boxRef}>
      <button
        type="button"
        className="admin-bell-btn"
        aria-label={unread ? `اعلان‌ها، ${unread.toLocaleString('fa-IR')} خوانده‌نشده` : 'اعلان‌ها'}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>
        {unread > 0 && <span className="admin-bell-badge" aria-hidden="true">{unread > 99 ? '۹۹+' : unread.toLocaleString('fa-IR')}</span>}
      </button>
      {open && (
        <div className="admin-bell-panel" role="dialog" aria-label="اعلان‌ها">
          <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
            <strong>اعلان‌ها</strong>
            <div className="row" style={{ gap: 6 }}>
              <button type="button" className="btn ghost sm" onClick={toggleMute} aria-pressed={muted}>
                {muted ? 'بی‌صدا' : 'باصدا'}
              </button>
              {unread > 0 && (
                <button type="button" className="btn ghost sm" onClick={markAll}>خواندن همه</button>
              )}
            </div>
          </div>
          {data.pending_acceptance > 0 && (
            <Link className="admin-bell-pending" href="/orders?status=pending" onClick={() => setOpen(false)}>
              {data.pending_acceptance} سفارش در انتظار پذیرش
            </Link>
          )}
          <div className="admin-bell-list">
            {!grouped.size && <p className="muted">اعلانی نیست</p>}
            {Array.from(grouped).map(([key, notes]) => {
              const queue = QUEUES[key] || { label: 'سایر اعلان‌ها', href: '/notifications' };
              return <section className="stack" key={key}>
                <Link href={queue.href} onClick={() => setOpen(false)}><strong>{queue.label}</strong></Link>
                <ul className="admin-bell-group">
                  {notes.map((note) => {
                    const href = note.entity_id && ['order', 'quote', 'ticket'].includes(key)
                      ? `${queue.href}/${note.entity_id}` : queue.href;
                    return <li key={note.id} className={note.read ? '' : 'is-unread'}>
                      <Link href={href} onClick={() => void markOne(note)}>
                        <strong>{note.title}</strong>
                        {note.body && <div className="muted">{note.body}</div>}
                        {note.created_at && <small className="muted">{formatJalali(note.created_at)}</small>}
                      </Link>
                    </li>;
                  })}
                </ul>
              </section>;
            })}
          </div>
        </div>
      )}
    </div>
  );
}
