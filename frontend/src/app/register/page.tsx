'use client';
import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import CodeForm from '@/components/auth/CodeForm';
import { useCountdown } from '@/components/auth/useCountdown';
import { getGuestToken } from '@/lib/guest';
import { safeNext } from '@/lib/loginRequired';
import { usePhoneConfig } from '@/components/auth/usePhoneConfig';

type Channel = 'email' | 'phone';
type Pending = { channel: Channel; email?: string; phone?: string; dev_code?: string; expires_in_sec: number; resend_after_sec?: number };

function RegisterInner() {
  const router = useRouter();
  const nextPath = safeNext(useSearchParams().get('next'), '/account');
  const toast = useToast();
  const [channel, setChannel] = useState<Channel>('email');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const { left, setLeft } = useCountdown(0);
  // Phone signup waits for SMS delivery (Kavenegar); until then the page is email-only (no phone UI at all).
  const { phoneOk } = usePhoneConfig();
  const via: Channel = phoneOk ? channel : 'email';

  async function mergeGuest() {
    const token = getGuestToken();
    if (!token) return;
    try { await api('/orders/cart/merge-guest', { method: 'POST', headers: { 'X-Guest-Token': token } }); } catch {}
  }

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const body = via === 'email'
        ? { email, password, full_name: fullName }
        : { phone, password, full_name: fullName };
      const r = await api<Pending>('/auth/register', { method: 'POST', auth: false, body: JSON.stringify(body) });
      const p: Pending = { ...r, channel: via, email: via === 'email' ? email : undefined, phone: via === 'phone' ? phone : undefined };
      setPending(p);
      setLeft(r.resend_after_sec ?? 60);
      if (r.dev_code) setCode(r.dev_code);
      toast.push('کد تأیید ارسال شد', 'ok');
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    if (!pending) return;
    setBusy(true);
    try {
      const r = await api<Pending>('/auth/register/resend', {
        method: 'POST', auth: false,
        body: JSON.stringify(pending.channel === 'email' ? { email: pending.email } : { phone: pending.phone }),
      });
      setPending({ ...pending, dev_code: r.dev_code });
      setLeft(r.resend_after_sec ?? 60);
      if (r.dev_code) setCode(r.dev_code);
      toast.push('کد دوباره ارسال شد', 'ok');
    } catch (ex: any) {
      if (ex?.status === 429 && ex?.retryAfter) setLeft(ex.retryAfter);
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function verify(e: React.FormEvent) {
    e.preventDefault();
    if (!pending) return;
    setBusy(true);
    try {
      const tokens = await api<TokenBundle>('/auth/register/verify', {
        method: 'POST', auth: false,
        body: JSON.stringify({
          email: pending.email, phone: pending.phone, code, full_name: fullName,
        }),
      });
      saveAuth(tokens);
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
    <div className="card stack fade-up auth-card">
      <h1 style={{ margin: 0 }}>{t.nav.register}</h1>
      <p className="muted" style={{ margin: 0 }}>{phoneOk
        ? 'با ایمیل یا شماره موبایل ثبت‌نام کنید، رمز بگذارید و کد تأیید را وارد کنید.'
        : 'با ایمیل ثبت‌نام کنید، رمز بگذارید و کد تأییدی را که به ایمیلتان می‌رسد وارد کنید.'}</p>
      {!pending ? (
        <form className="stack" onSubmit={start}>
          {phoneOk && (
            <div className="row" style={{ gap: 6 }}>
              <button type="button" className={`chip ${channel === 'email' ? 'active' : ''}`} onClick={() => setChannel('email')}>{t.auth.via_email}</button>
              <button type="button" className={`chip ${channel === 'phone' ? 'active' : ''}`} onClick={() => setChannel('phone')}>{t.auth.via_phone}</button>
            </div>
          )}
          <label className="label" htmlFor="name">{t.auth.full_name}</label>
          <input id="name" className="input" autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
          {via === 'email' ? (
            <>
              <label className="label" htmlFor="email">{t.auth.email}</label>
              <input id="email" className="input" type="email" dir="ltr" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </>
          ) : (
            <>
              <label className="label" htmlFor="phone">{t.auth.phone}</label>
              <input id="phone" className="input" dir="ltr" inputMode="tel" autoComplete="tel" placeholder="09xxxxxxxxx" value={phone} onChange={(e) => setPhone(e.target.value)} required />
            </>
          )}
          <label className="label" htmlFor="pass">{t.auth.password}</label>
          <input id="pass" className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>{t.auth.min8}</p>
          <button className="btn lg block" type="submit" disabled={busy}>{t.auth.submit_register}</button>
        </form>
      ) : (
        <>
          <p className="muted" style={{ margin: 0 }}>
            کد را به {pending.channel === 'email' ? pending.email : pending.phone} ارسال کردیم.
          </p>
          <CodeForm
            code={code} setCode={setCode} devCode={pending.dev_code} left={left}
            onResend={resend} onSubmit={verify} busy={busy} submitLabel={t.auth.verify}
          />
        </>
      )}
      <Link href={`/login?next=${encodeURIComponent(nextPath)}`}>{t.nav.login}</Link>
    </div>
  );
}


export default function RegisterPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 220 }} />}>
      <RegisterInner />
    </Suspense>
  );
}
