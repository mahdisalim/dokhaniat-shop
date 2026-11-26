'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { validateSession } from '@/lib/api';
import { loginPath } from '@/lib/loginRequired';
import { t } from '@/lib/i18n';
import TicketsPanel from '@/components/support/TicketsPanel';

export default function NewTicketPage() {
  const router = useRouter();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) {
        router.replace(loginPath('/support/tickets/new', 'ticket'));
        return;
      }
      setReady(true);
    })();
    return () => { cancelled = true; };
  }, [router]);

  if (!ready) return <div className="card skeleton" style={{ height: 220 }} />;

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>{t.support.new_ticket}</h1>
      <p className="muted" style={{ margin: 0 }}>
        موضوع را بنویسید و ارسال کنید. پاسخ‌ها را در{' '}
        <Link href="/account/support">{t.support.my_tickets}</Link> می‌بینید.
      </p>
      <TicketsPanel showList={false} />
    </div>
  );
}
