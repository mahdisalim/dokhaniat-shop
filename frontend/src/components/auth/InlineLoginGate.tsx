'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState, type ReactNode } from 'react';
import { validateSession } from '@/lib/api';
import { loginPath, reasonText } from '@/lib/loginRequired';
import OtpForm from './OtpForm';
import { usePhoneConfig } from './usePhoneConfig';

export default function InlineLoginGate({ reason, children }: { reason: string; children: ReactNode }) {
  const pathname = usePathname();
  const { phoneOk } = usePhoneConfig();
  const [next, setNext] = useState('');
  const [signedIn, setSignedIn] = useState<boolean | null>(null);

  useEffect(() => {
    let current = true;
    validateSession().then((session) => {
      if (!current) return;
      setNext(window.location.pathname + window.location.search + window.location.hash);
      setSignedIn(Boolean(session));
    });
    return () => { current = false; };
  }, [pathname]);

  if (signedIn === null) return <div className="card skeleton" style={{ minHeight: 220 }} aria-busy="true" />;
  if (signedIn) return children;

  const notice = reason === 'account' && pathname.startsWith('/account/orders') ? 'order-tracking'
    : reason === 'account' && pathname.startsWith('/account/notifications') ? 'notifications'
    : reason === 'account' && pathname.startsWith('/account/quotes') ? 'quote'
    : reason;
  const href = loginPath(next, notice);
  return (
    <section className="card auth-card stack" aria-labelledby="gate-title">
      <h1 id="gate-title">ورود یا ثبت‌نام</h1>
      <p className="muted">{reasonText(notice)}</p>
      {phoneOk && <OtpForm onSuccess={() => setSignedIn(true)} />}
      <Link className={phoneOk ? 'btn secondary' : 'btn'} href={href}>{phoneOk ? 'روش‌های دیگر ورود' : 'ورود با رمز عبور'}</Link>
      <Link className="btn ghost" href={`${href}&mode=register`}>حساب ندارید؟ ثبت‌نام</Link>
    </section>
  );
}
