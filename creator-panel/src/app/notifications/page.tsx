'use client';
import { useEffect, useState } from 'react';
import { creatorApi } from '@/lib/creator';
export default function Notifications() {
  const [rows, setRows] = useState<
      { id: number; action: string; reason: string }[]
    >([]),
    [msg, setMsg] = useState('');
  useEffect(() => {
    creatorApi<typeof rows>('/me/notifications')
      .then(setRows)
      .catch((e) => setMsg(e.message));
  }, []);
  const actions: Record<string, string> = {
    approve: 'تأیید شد',
    reject: 'رد شد',
    'request-changes': 'نیاز به اصلاح',
    suspend: 'تعلیق شد',
    reactivate: 'دوباره فعال شد',
    unpublish: 'از انتشار خارج شد',
  };
  return (
    <section className="card">
      <h1>اعلان‌ها</h1>
      <p role="status">{msg || (!rows.length ? 'اعلانی ندارید' : '')}</p>
      <ul>
        {rows.map((r) => (
          <li key={r.id}>
            {actions[r.action]} {r.reason}
          </li>
        ))}
      </ul>
    </section>
  );
}
