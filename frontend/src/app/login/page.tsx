'use client';
import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import RegisterForm from '@/components/auth/RegisterForm';
import LoginMethods from '@/components/auth/LoginMethods';
import { reasonNotice, safeNext } from '@/lib/loginRequired';
import { t } from '@/lib/i18n';

function AuthCard() {
  const params = useSearchParams();
  const router = useRouter();
  const nextPath = safeNext(params.get('next'), '/account');
  const notice = reasonNotice(params.get('reason'));
  const [register, setRegister] = useState(params.get('mode') === 'register');

  return (
    <div className="card stack fade-up auth-card">
      <h1 style={{ margin: 0 }}>ورود یا ثبت‌نام</h1>
      {notice && <p className="login-reason-notice" style={{ margin: 0 }}>{notice}</p>}
      <div className="row" role="group" aria-label="ورود یا ثبت‌نام">
        <button type="button" className={`chip ${register ? '' : 'active'}`} aria-pressed={!register} onClick={() => setRegister(false)}>{t.nav.login}</button>
        <button type="button" className={`chip ${register ? 'active' : ''}`} aria-pressed={register} onClick={() => setRegister(true)}>{t.nav.register}</button>
      </div>
      {register ? <RegisterForm /> : <LoginMethods nextPath={nextPath} onSuccess={() => router.push(nextPath)} />}
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 220 }} />}>
      <AuthCard />
    </Suspense>
  );
}
