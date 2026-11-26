'use client';
import { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { reasonText, safeNext } from '@/lib/loginRequired';

function Inner() {
  const sp = useSearchParams();
  const next = safeNext(sp.get('next'), '/account');
  const reason = sp.get('reason') || '';
  const loginHref = `/login?next=${encodeURIComponent(next)}`;
  const registerHref = `/register?next=${encodeURIComponent(next)}`;
  return (
    <div className="login-required-wrap">
      <div className="card stack login-required-card fade-up">
        <h1 style={{ margin: 0 }}>ورود یا ثبت‌نام</h1>
        <p style={{ margin: 0 }}>{reasonText(reason)}</p>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <Link className="btn lg" href={loginHref}>ورود</Link>
          <Link className="btn lg secondary" href={registerHref}>ثبت‌نام</Link>
        </div>
      </div>
    </div>
  );
}

export default function LoginRequiredPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 180, maxWidth: 420, margin: '3rem auto' }} />}>
      <Inner />
    </Suspense>
  );
}
