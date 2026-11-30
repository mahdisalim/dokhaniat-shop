'use client';
import { useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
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

export default function RegisterForm() {
  const router = useRouter();
  const nextPath = safeNext(useSearchParams().get('next'), '/account');
  const toast = useToast();
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [ticket, setTicket] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const { left, setLeft } = useCountdown(0);
  // Phone signup waits for SMS delivery (Kavenegar); until then the page is email-only (no phone UI at all).
  const { phoneOk } = usePhoneConfig();
  const via: Channel = phoneOk ? 'phone' : 'email';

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
        ? { email, password }
        : { phone };
      const r = await api<Pending>(via === 'phone' ? '/auth/register/phone/request' : '/auth/register', { method: 'POST', auth: false, body: JSON.stringify(body) });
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
      const r = await api<Pending>(pending.channel === 'phone' ? '/auth/register/phone/request' : '/auth/register/resend', {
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
      if (pending.channel === 'phone') {
        const { ticket } = await api<{ ticket: string }>('/auth/register/phone/verify', {
          method: 'POST', auth: false, body: JSON.stringify({ phone: pending.phone, code }),
        });
        setPassword('');
        setTicket(ticket);
        return;
      }
      const tokens = await api<TokenBundle>('/auth/register/verify', {
        method: 'POST', auth: false,
        body: JSON.stringify({
          email: pending.email, phone: pending.phone, code,
        }),
      });
      await finish(tokens);
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function finish(tokens: TokenBundle) {
    saveAuth(tokens);
    await mergeGuest();
    toast.push('حساب تأیید شد', 'ok');
    router.push(nextPath);
  }

  async function complete(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await finish(await api<TokenBundle>('/auth/register/phone/complete', {
        method: 'POST', auth: false, body: JSON.stringify({ ticket, password }),
      }));
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  function restart() {
    setPending(null);
    setTicket('');
    setCode('');
    setPassword('');
    setLeft(0);
  }

  const passwordField = (
    <>
      <label className="label" htmlFor="pass">{t.auth.password}</label>
      <input id="pass" className="input" type="password" autoComplete="new-password" value={password}
        onChange={(e) => setPassword(e.target.value)} required minLength={8} maxLength={128} />
      <p className="muted" style={{ fontSize: 12, margin: 0 }}>{t.auth.min8}</p>
    </>
  );

  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>{phoneOk
        ? 'شماره موبایل را تأیید کنید و سپس برای حساب خود رمز بگذارید.'
        : 'با ایمیل ثبت‌نام کنید، رمز بگذارید و کد تأییدی را که به ایمیلتان می‌رسد وارد کنید.'}</p>
      {ticket ? (
        <form className="stack" onSubmit={complete}>
          {passwordField}
          <button className="btn lg block" type="submit" disabled={busy}>ساخت حساب</button>
          <button className="chip" type="button" onClick={restart} disabled={busy}>شروع دوباره</button>
        </form>
      ) : !pending ? (
        <form className="stack" onSubmit={start}>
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
          {via === 'email' && passwordField}
          <button className="btn lg block" type="submit" disabled={busy}>{via === 'phone' ? 'دریافت کد' : t.auth.submit_register}</button>
        </form>
      ) : (
        <>
          <p className="muted" style={{ margin: 0 }}>
            کد را به {pending.channel === 'email' ? pending.email : pending.phone} ارسال کردیم.
          </p>
          <CodeForm
            code={code} setCode={setCode} devCode={pending.dev_code} left={left}
            onResend={resend} onSubmit={verify} busy={busy} submitLabel={pending.channel === 'phone' ? 'تأیید شماره' : t.auth.verify}
          />
          <button className="chip" type="button" onClick={restart} disabled={busy}>تغییر شماره یا ایمیل</button>
        </>
      )}
    </div>
  );
}
