'use client';
import { bev } from '@/lib/brand';
import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import RegisterForm from '@/components/auth/RegisterForm';
import { api, ApiError, saveAuth, TokenBundle } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { getGuestToken } from '@/lib/guest';
import OtpForm from '@/components/auth/OtpForm';
import { reasonNotice, safeNext } from '@/lib/loginRequired';
import CodeForm from '@/components/auth/CodeForm';
import { useCountdown } from '@/components/auth/useCountdown';
import { usePhoneConfig } from '@/components/auth/usePhoneConfig';

function LoginInner() {
  const router = useRouter();
  const sp = useSearchParams();
  const nextPath = safeNext(sp.get('next'), '/account');
  const toast = useToast();
  const [tab, setTab] = useState<'password' | 'otp'>('otp');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<{ identifier: string; dev_code?: string } | null>(null);
  const [code, setCode] = useState('');
  const { left, setLeft } = useCountdown(0);
  const { phoneOk } = usePhoneConfig();

  async function mergeGuest() {
    const token = getGuestToken();
    if (!token) return;
    try { await api('/orders/cart/merge-guest', { method: 'POST', headers: { 'X-Guest-Token': token } }); } catch {}
  }

  async function resendVerify(ident: string) {
    // Show the code form right away; a code sent moments ago (signup) is still valid.
    setPending((p) => p || { identifier: ident });
    try {
      const r = await api<{ dev_code?: string; expires_in_sec: number; resend_after_sec?: number }>('/auth/register/resend', {
        method: 'POST', auth: false, body: JSON.stringify({ identifier: ident }),
      });
      setPending({ identifier: ident, dev_code: r.dev_code });
      setLeft(r.resend_after_sec ?? 60);
      if (r.dev_code) setCode(r.dev_code);
      toast.push(t.auth.unverified_hint, 'ok');
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 429) {
        setLeft(e.retryAfter || 60);
        toast.push('کدی که به‌تازگی فرستادیم هنوز معتبر است؛ آن را وارد کنید.', 'ok');
      } else {
        toast.push(String(e.message || e), 'danger');
      }
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const tokens = await api<TokenBundle>('/auth/login', {
        method: 'POST', auth: false,
        body: JSON.stringify({ identifier, password }),
      });
      saveAuth(tokens);
      window.dispatchEvent(new Event(bev('auth')));
      await mergeGuest();
      toast.push('خوش آمدید', 'ok');
      router.push(nextPath);
    } catch (ex: any) {
      if (ex instanceof ApiError && ex.code === 'unverified') {
        await resendVerify(identifier);
      } else {
        toast.push(String(ex.message || ex), 'danger');
      }
    } finally {
      setBusy(false);
    }
  }

  async function verifyPending(e: React.FormEvent) {
    e.preventDefault();
    if (!pending) return;
    setBusy(true);
    try {
      const tokens = await api<TokenBundle>('/auth/register/verify', {
        method: 'POST', auth: false,
        body: JSON.stringify({ identifier: pending.identifier, code }),
      });
      saveAuth(tokens);
      window.dispatchEvent(new Event(bev('auth')));
      await mergeGuest();
      toast.push('حساب تأیید شد', 'ok');
      router.push(nextPath);
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      {pending ? (
        <>
          <p className="muted" style={{ margin: 0 }}>{t.auth.unverified_hint}</p>
          <CodeForm
            code={code} setCode={setCode} devCode={pending.dev_code} left={left}
            onResend={() => resendVerify(pending.identifier)}
            onSubmit={verifyPending} busy={busy} submitLabel={t.auth.verify}
          />
        </>
      ) : (
        <>
          {phoneOk && (
            <div className="row" style={{ gap: 6 }}>
              <button type="button" className={`chip ${tab === 'password' ? 'active' : ''}`} onClick={() => setTab('password')}>{t.auth.tab_password}</button>
              <button type="button" className={`chip ${tab === 'otp' ? 'active' : ''}`} onClick={() => setTab('otp')}>{t.auth.tab_otp}</button>
            </div>
          )}
          {phoneOk && tab === 'otp' ? (
            <>
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>{t.auth.otp_hint}</p>
              <OtpForm onSuccess={() => router.push(nextPath)} />
            </>
          ) : (
            <form className="stack" onSubmit={submit}>
              <label className="label" htmlFor="ident">{phoneOk ? t.auth.identifier : t.auth.email}</label>
              <input id="ident" className="input" dir="ltr" autoComplete="username" inputMode={phoneOk ? undefined : 'email'}
                placeholder={phoneOk ? t.auth.identifier_ph : 'name@example.com'}
                value={identifier} onChange={(e) => setIdentifier(e.target.value)} required />
              <label className="label" htmlFor="pass">{t.auth.password}</label>
              <input id="pass" className="input" type="password" autoComplete="current-password" value={password}
                onChange={(e) => setPassword(e.target.value)} required />
              <button className="btn lg block" type="submit" disabled={busy}>{t.auth.submit_login}</button>
              <Link href={`/forgot?next=${encodeURIComponent(nextPath)}`}>{t.auth.forgot}</Link>
            </form>
          )}
        </>
      )}
    </div>
  );
}


function AuthCard() {
  const params = useSearchParams();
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
      {register ? <RegisterForm /> : <LoginInner />}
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
