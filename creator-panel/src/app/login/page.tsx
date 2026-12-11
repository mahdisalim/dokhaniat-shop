'use client';
import { FormEvent, useEffect, useState } from 'react';
import { api, saveAuth, TokenBundle } from '@/lib/api';

type Step = 'login' | 'phone' | 'verify' | 'password';
const titles: Record<Step, string> = {
  login: 'ورود تولیدکننده',
  phone: 'عضویت با موبایل',
  verify: 'تأیید شماره موبایل',
  password: 'تعیین رمز عبور',
};
const actions: Record<Step, string> = {
  login: 'ورود',
  phone: 'ارسال کد پیامکی',
  verify: 'تأیید کد',
  password: 'ساخت حساب',
};
type TermsSummary = { version: string };
export default function Login() {
  const [step, setStep] = useState<Step>('login'),
    [phone, setPhone] = useState(''),
    [ticket, setTicket] = useState(''),
    [msg, setMsg] = useState(''),
    [busy, setBusy] = useState(false),
    [recover, setRecover] = useState(false),
    [recoverySent, setRecoverySent] = useState(false),
    [acceptTerms, setAcceptTerms] = useState(false),
    [termsVersion, setTermsVersion] = useState(''),
    [termsError, setTermsError] = useState('');
  useEffect(() => {
    if (step !== 'password' || recover) return;
    let active = true;
    setTermsVersion('');
    setTermsError('');
    api<TermsSummary>('/auth/terms?persona=creator', { auth: false })
      .then((terms) => { if (active) { setTermsVersion(terms.version); setTermsError(''); } })
      .catch(() => { if (active) setTermsError('متن قوانین بارگذاری نشد؛ صفحه را تازه‌سازی کنید.'); });
    return () => { active = false; };
  }, [step, recover]);
  const post = <T,>(path: string, body: unknown) =>
    api<T>(path, { method: 'POST', auth: false, body: JSON.stringify(body) });
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setMsg('');
    try {
      if (recover) {
        if (!recoverySent) {
          await post('/auth/password/forgot', { identifier: phone });
          setRecoverySent(true);
          setMsg('اگر این شماره در حساب تولیدکننده تأیید شده باشد، کد بازیابی پیامک می‌شود.');
        } else {
          await post('/auth/password/reset', {
            identifier: phone,
            code: f.get('recoveryCode'),
            new_password: f.get('newPassword'),
          });
          setRecover(false);
          setRecoverySent(false);
          setStep('login');
          setMsg('رمز عبور تغییر کرد. حالا با رمز جدید وارد شوید.');
        }
        return;
      }
      if (step === 'phone') {
        const r = await post<{ dev_code?: string }>(
          '/auth/creator/register/request',
          { identifier: phone },
        );
        setStep('verify');
        setMsg(r.dev_code ? 'کد توسعه ' + r.dev_code : 'کد تأیید پیامک شد');
        return;
      }
      if (step === 'verify') {
        const r = await post<{ ticket: string }>(
          '/auth/creator/register/verify',
          { identifier: phone, code: f.get('code') },
        );
        setTicket(r.ticket);
        setStep('password');
        return;
      }
      const t =
        step === 'password'
          ? await post<TokenBundle>('/auth/creator/register/complete', {
              ticket,
              password: f.get('password'),
              accept_terms: acceptTerms,
              terms_version: termsVersion,
            })
          : await post<TokenBundle>('/auth/login', {
              identifier: phone,
              password: f.get('password'),
            });
      if (t.role !== 'content_creator') throw Error('این حساب تولیدکننده نیست');
      saveAuth(t);
      location.assign(step === 'password' ? '/profile' : '/');
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" onSubmit={submit}>
      <h1>{recover ? 'بازیابی رمز تولیدکننده' : titles[step]}</h1>
      <label>
        شماره موبایل
        <input
          className="input"
          type="tel"
          dir="ltr"
          autoComplete="tel"
          required
          readOnly={recover ? recoverySent : step === 'verify' || step === 'password'}
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
        />
      </label>
      {!recover && step === 'verify' && (
        <label>
          کد پیامکی
          <input
            className="input"
            name="code"
            autoComplete="one-time-code"
            inputMode="numeric"
            required
          />
        </label>
      )}
      {recover && recoverySent && (
        <>
          <label>
            کد بازیابی پیامکی
            <input className="input" name="recoveryCode" autoComplete="one-time-code" inputMode="numeric" required />
          </label>
          <label>
            رمز جدید
            <input className="input" name="newPassword" type="password" autoComplete="new-password" minLength={8} required />
          </label>
        </>
      )}
      {!recover && (step === 'password' || step === 'login') && (
        <label>
          رمز عبور
          <input
            className="input"
            name="password"
            type="password"
            autoComplete={
              step === 'password' ? 'new-password' : 'current-password'
            }
            minLength={step === 'password' ? 8 : 1}
            required
          />
        </label>
      )}
      {!recover && step === 'password' && (
        <>
          <div className="row" style={{ alignItems: 'flex-start', gap: 8 }}>
            <input id="accept-terms" type="checkbox" checked={acceptTerms} onChange={(e) => setAcceptTerms(e.target.checked)} />
            <span><label htmlFor="accept-terms">متن </label><a href="/terms" target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>قوانین و مقررات</a><label htmlFor="accept-terms"> را خوانده‌ام و می‌پذیرم.</label></span>
          </div>
          {termsError && <p role="alert" className="muted">{termsError}</p>}
        </>
      )}
      <p role="status">{msg}</p>
      <button className="btn" disabled={busy || (!recover && step === 'password' && (!acceptTerms || !termsVersion))}>
        {recover ? recoverySent ? 'تغییر رمز' : 'ارسال کد بازیابی' : actions[step]}
      </button>
      {recover ? (
        <button type="button" className="btn ghost" onClick={() => { setRecover(false); setRecoverySent(false); setMsg(''); }}>
          بازگشت به ورود
        </button>
      ) : (
        <>
          {step === 'login' && <button type="button" className="btn ghost" onClick={() => { setRecover(true); setRecoverySent(false); setMsg(''); }}>
            رمز را فراموش کرده‌ام
          </button>}
          <button type="button" className="btn ghost" onClick={() => { setStep(step === 'login' ? 'phone' : 'login'); setTicket(''); setAcceptTerms(false); setMsg(''); }}>
            {step === 'login' ? 'ساخت حساب جدید' : 'بازگشت به ورود'}
          </button>
        </>
      )}
    </form>
  );
}
