'use client';
import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { api } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { useCountdown } from '@/components/auth/useCountdown';
import { usePhoneConfig } from '@/components/auth/usePhoneConfig';
import SpamHint from '@/components/auth/SpamHint';
import { safeNext } from '@/lib/loginRequired';
import { asciiDigits } from '@/lib/digits';

function ForgotInner() {
  const router = useRouter();
  const nextPath = safeNext(useSearchParams().get('next'), '/account');
  const loginHref = `/login?next=${encodeURIComponent(nextPath)}`;
  const toast = useToast();
  const [identifier, setIdentifier] = useState('');
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState('');
  const [devCode, setDevCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const { left, setLeft } = useCountdown(0);
  const { phoneOk } = usePhoneConfig();

  async function requestCode() {
    setBusy(true);
    try {
      const r = await api<{ ok: boolean; message: string; dev_code?: string; expires_in_sec?: number; resend_after_sec?: number }>(
        '/auth/password/forgot',
        { method: 'POST', auth: false, body: JSON.stringify({ identifier: asciiDigits(identifier) }) },
      );
      setSent(true);
      setLeft(r.resend_after_sec ?? 60);
      setDevCode(r.dev_code || '');
      if (r.dev_code) setCode(r.dev_code);
      toast.push(r.message, 'ok');
    } catch (ex: any) {
      if (ex?.status === 429 && ex?.retryAfter) setLeft(ex.retryAfter);
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!sent) { await requestCode(); return; }
    setBusy(true);
    try {
      const r = await api<{ message: string }>('/auth/password/reset', {
        method: 'POST', auth: false,
        body: JSON.stringify({ identifier: asciiDigits(identifier), code: asciiDigits(code), new_password: newPassword }),
      });
      toast.push(r.message || 'رمز به‌روز شد', 'ok');
      router.push(loginHref);
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card stack fade-up auth-card">
      <h1 style={{ margin: 0 }}>{t.auth.forgot_title}</h1>
      <p className="muted" style={{ margin: 0 }}>{phoneOk ? t.auth.forgot_hint : 'ایمیل حساب خود را وارد کنید تا کد بازیابی رمز برایتان ارسال شود.'}</p>
      <form className="stack" onSubmit={onSubmit}>
        <label className="label" htmlFor="ident">{phoneOk ? t.auth.identifier : t.auth.email}</label>
        <input id="ident" className="input" dir="ltr" inputMode={phoneOk ? undefined : 'email'} autoComplete="username" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required disabled={sent} />
        {sent && (
          <>
            <label className="label" htmlFor="otp-code">{t.auth.code}</label>
            <input id="otp-code" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code"
              value={code} onChange={(e) => setCode(e.target.value)} required />
            {devCode ? <p className="muted" style={{ fontSize: 12 }}>کد آزمایشی (DevLog): {devCode}</p> : null}
            <label className="label" htmlFor="np">{t.auth.new_password}</label>
            <input id="np" className="input" type="password" autoComplete="new-password" minLength={8}
              value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required />
            <p className="muted" style={{ fontSize: 12, margin: 0 }}>{t.auth.min8}</p>
          </>
        )}
        <button className="btn lg block" type="submit" disabled={busy}>
          {sent ? t.auth.submit_reset : t.auth.send_code}
        </button>
        {sent && (
          <button type="button" className="btn ghost sm" disabled={left > 0 || busy} onClick={requestCode}>
            {left > 0 ? `ارسال مجدد (${left})` : t.auth.resend}
          </button>
        )}
        {sent && <SpamHint />}
      </form>
      <Link href={loginHref}>{t.nav.login}</Link>
    </div>
  );
}

export default function ForgotPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 220 }} />}>
      <ForgotInner />
    </Suspense>
  );
}
