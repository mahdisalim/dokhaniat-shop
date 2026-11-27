'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';
import { UNREAD_EVENT, type Inbox } from '@/lib/notify';

const CH_FA: Record<string, string> = { in_app: 'پنل', sms: 'پیامک', email: 'ایمیل' };

function when(iso: string | null) {
  if (!iso) return '';
  try { return new Date(iso).toLocaleString('fa-IR', { dateStyle: 'medium', timeStyle: 'short' }); } catch { return ''; }
}

export default function NotificationsPage() {
  const { profile, loading, error } = useVendor();
  const [box, setBox] = useState<Inbox | null>(null);
  const [err, setErr] = useState('');
  const load = () => vapi<Inbox>('/me/notifications?limit=50').then(setBox).catch((e) => setErr((e as Error).message));
  useEffect(() => { if (profile) load(); }, [profile]);
  async function readAll() {
    try {
      await vapi('/me/notifications/read', { method: 'POST', body: JSON.stringify({ all: true }) });
      window.dispatchEvent(new Event(UNREAD_EVENT));
      await load();
    } catch (e) { setErr((e as Error).message); }
  }
  async function open(id: number) {
    try { await vapi('/me/notifications/read', { method: 'POST', body: JSON.stringify({ ids: [id] }) }); window.dispatchEvent(new Event(UNREAD_EVENT)); } catch { /* best effort */ }
  }
  if (loading || !profile || !box) return <><Msg kind="err" text={error || err} /><Loading /></>;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>اعلان‌ها</h1>
        <div className="row">
          {box.unread > 0 && <button className="btn secondary sm" onClick={readAll}>علامت‌گذاری همه به‌عنوان خوانده‌شده</button>}
          <Link className="btn secondary sm" href="/settings">تنظیمات</Link>
        </div>
      </div>
      <Msg kind="err" text={err} />
      {box.items.length === 0 ? (
        <Empty title="اعلانی ندارید" body="سفارش‌های جدید، نتیجهٔ بررسی مدارک و یادآوری انقضای مجوزها اینجا نمایش داده می‌شوند." />
      ) : (
        <ul className="vp-inbox">
          {box.items.map((n) => (
            <li key={n.id} className={n.read ? '' : 'unread'}>
              <div className="vp-inbox-head">
                <b>{!n.read && <span className="sr-only">خوانده‌نشده: </span>}{n.title_fa}</b>
                <time className="muted" dateTime={n.created_at || undefined}>{when(n.created_at)}</time>
              </div>
              {n.body_fa && <p>{n.body_fa}</p>}
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <small className="muted">{n.channels.map((c) => CH_FA[c] || c).join(' · ')}</small>
                {n.link && <Link className="btn secondary sm" href={n.link} onClick={() => open(n.id)}>مشاهده</Link>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
