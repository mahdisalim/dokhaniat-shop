'use client';
import { useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import CodeForm from '@/components/auth/CodeForm';
import { useCountdown } from '@/components/auth/useCountdown';
import { getGuestToken } from '@/lib/guest';
import { safeNext } from '@/lib/loginRequired';
import { usePhoneConfig } from '@/components/auth/usePhoneConfig';
import { asciiDigits } from '@/lib/digits';

type Channel = 'email' | 'phone';
type Pending = { identifier: string; dev_code?: string; resend_after_sec?: number };
type TermsSummary = { version: string };

export default function RegisterForm() {
  const router = useRouter();
  const nextPath = safeNext(useSearchParams().get('next'), '/account');
  const toast = useToast();
  const { phoneOk } = usePhoneConfig();
  const [channel, setChannel] = useState<Channel>('phone');
  const [identifier, setIdentifier] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState('');
  const [ticket, setTicket] = useState('');
  const [password, setPassword] = useState('');
  const [acceptTerms, setAcceptTerms] = useState(false);
  const [termsVersion, setTermsVersion] = useState('');
  const [termsError, setTermsError] = useState('');
  const [busy, setBusy] = useState(false);
  const { left, setLeft } = useCountdown(0);
  const via = phoneOk ? channel : 'email';

  useEffect(() => {
    let active = true;
    api<TermsSummary>('/auth/terms?persona=customer', { auth: false })
      .then((terms) => { if (active) { setTermsVersion(terms.version); setTermsError(''); } })
      .catch(() => { if (active) setTermsError('متن قوانین بارگذاری نشد؛ صفحه را تازه‌سازی کنید.'); });
    return () => { active = false; };
  }, []);

  async function sendCode(value: string) {
    const normalizedIdentifier = asciiDigits(value);
    setBusy(true);
    try {
      const result = await api<Pending>('/auth/register/verified/request', {
        method: 'POST', auth: false, body: JSON.stringify({ identifier: normalizedIdentifier }),
      });
      setPending({ ...result, identifier: normalizedIdentifier });
      setCode(result.dev_code ?? '');
      setLeft(result.resend_after_sec ?? 60);
      toast.push('کد تأیید ارسال شد', 'ok');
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
      const result = await api<{ ticket: string }>('/auth/register/verified/verify', {
        method: 'POST', auth: false, body: JSON.stringify({ identifier: asciiDigits(pending.identifier), code: asciiDigits(code) }),
      });
      setTicket(result.ticket);
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function complete(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const tokens = await api<TokenBundle>('/auth/register/verified/complete', {
        method: 'POST', auth: false,
        body: JSON.stringify({ ticket, password, accept_terms: acceptTerms, terms_version: termsVersion }),
      });
      saveAuth(tokens);
      const guest = getGuestToken();
      if (guest) {
        try {
          await api('/orders/cart/merge-guest', { method: 'POST', headers: { 'X-Guest-Token': guest } });
        } catch { /* The guest cart can be recovered independently. */ }
      }
      toast.push('حساب ساخته شد', 'ok');
      router.push(nextPath);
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
    setAcceptTerms(false);
    setLeft(0);
  }

  if (ticket) {
    return (
      <form className="stack" onSubmit={complete}>
        <p className="muted" style={{ margin: 0 }}>برای ساخت حساب رمز عبور تعیین کنید.</p>
        <label className="label" htmlFor="pass">{t.auth.password}</label>
        <input id="pass" className="input" type="password" autoComplete="new-password" value={password}
          onChange={(e) => setPassword(e.target.value)} required minLength={8} maxLength={128} />
        <p className="muted" style={{ fontSize: 12, margin: 0 }}>{t.auth.min8}</p>
        <div className="row" style={{ alignItems: 'flex-start', gap: 8 }}>
          <input id="accept-terms" type="checkbox" checked={acceptTerms} onChange={(e) => setAcceptTerms(e.target.checked)} />
          <span><a href="/terms" target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>قوانین و مقررات</a><label htmlFor="accept-terms"> را خوانده‌ام و می‌پذیرم.</label></span>
        </div>
        {termsError && <p role="alert" className="muted">{termsError}</p>}
        <button className="btn lg block" type="submit" disabled={busy || !acceptTerms || !termsVersion}>ساخت حساب</button>
        <button className="chip" type="button" onClick={restart} disabled={busy}>شروع دوباره</button>
      </form>
    );
  }

  if (pending) {
    return (
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>کد را به <bdi>{pending.identifier}</bdi> ارسال کردیم.</p>
        <CodeForm
          code={code} setCode={setCode} devCode={pending.dev_code} left={left}
          onResend={() => sendCode(pending.identifier)} onSubmit={verify} busy={busy} submitLabel="تأیید کد"
        />
        <button className="chip" type="button" onClick={restart} disabled={busy}>تغییر شماره یا ایمیل</button>
      </div>
    );
  }

  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); void sendCode(identifier.trim()); }}>
      {phoneOk && (
        <div className="row" role="group" aria-label="روش ثبت‌نام">
          {(['phone', 'email'] as const).map((method) => (
            <button type="button" key={method} className={`chip ${via === method ? 'active' : ''}`}
              aria-pressed={via === method} disabled={busy} onClick={() => {
                if (method !== via) setIdentifier('');
                setChannel(method);
              }}>
              {method === 'phone' ? t.auth.via_phone : t.auth.via_email}
            </button>
          ))}
        </div>
      )}
      <label className="label" htmlFor={via}>{via === 'phone' ? t.auth.phone : t.auth.email}</label>
      <input id={via} className="input" dir="ltr" type={via === 'phone' ? 'tel' : 'email'}
        autoComplete={via === 'phone' ? 'tel' : 'email'} value={identifier}
        onChange={(e) => setIdentifier(e.target.value)} required />
      <button className="btn lg block" type="submit" disabled={busy}>دریافت کد</button>
    </form>
  );
}
