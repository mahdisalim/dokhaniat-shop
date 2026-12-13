'use client';
import { FormEvent, useEffect, useState } from 'react';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import { asciiDigits } from '@/lib/digits';
import { BRAND } from '@/lib/brand';
import './login.css';

type Step = 'login' | 'otp-phone' | 'otp-code' | 'phone' | 'verify' | 'password';
const titles: Record<Step, string> = {
  login: 'ورود به پنل تولیدکنندگان',
  'otp-phone': 'ورود با کد پیامکی',
  'otp-code': 'تأیید کد ورود',
  phone: 'عضویت تولیدکنندگان محتوا و بلاگرها',
  verify: 'تأیید شماره موبایل',
  password: 'تعیین رمز عبور',
};
const actions: Record<Step, string> = {
  login: 'ورود',
  'otp-phone': 'ارسال کد ورود',
  'otp-code': 'ورود',
  phone: 'ارسال کد پیامکی',
  verify: 'تأیید کد',
  password: 'ساخت حساب',
};
const descriptions: Record<Step, string> = {
  login: 'با شماره موبایل و رمز حساب تولیدکننده خود وارد شوید.',
  'otp-phone': 'شماره موبایل حساب تولیدکننده خود را وارد کنید تا کد ورود دریافت کنید.',
  'otp-code': 'کد پیامک‌شده را برای ورود وارد کنید.',
  phone: 'برای شروع ساخت حساب تولیدکننده، شماره موبایل خود را وارد کنید.',
  verify: 'کد پیامک‌شده به شماره موبایل خود را وارد کنید.',
  password: 'یک رمز عبور انتخاب کنید و قوانین را بخوانید و بپذیرید.',
};
type TermsSummary = { version: string };
type SignupConfig = { phone_signup_enabled: boolean };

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
    [termsError, setTermsError] = useState(''),
    [otpLoginEnabled, setOtpLoginEnabled] = useState(false);
  useEffect(() => {
    let active = true;
    api<SignupConfig>('/auth/signup-config', { auth: false })
      .then((config) => { if (active) setOtpLoginEnabled(Boolean(config.phone_signup_enabled)); })
      .catch(() => { if (active) setOtpLoginEnabled(false); });
    return () => { active = false; };
  }, []);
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
          await post('/auth/password/forgot', { identifier: asciiDigits(phone) });
          setRecoverySent(true);
          setMsg('اگر این شماره در حساب تولیدکننده تأیید شده باشد، کد بازیابی پیامک می‌شود.');
        } else {
          await post('/auth/password/reset', {
            identifier: asciiDigits(phone),
            code: asciiDigits(f.get('recoveryCode')),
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
          { identifier: asciiDigits(phone) },
        );
        setStep('verify');
        setMsg(r.dev_code ? 'کد توسعه ' + r.dev_code : 'کد تأیید پیامک شد');
        return;
      }
      if (step === 'verify') {
        const r = await post<{ ticket: string }>(
          '/auth/creator/register/verify',
          { identifier: asciiDigits(phone), code: asciiDigits(f.get('code')) },
        );
        setTicket(r.ticket);
        setStep('password');
        return;
      }
      if (step === 'otp-phone') {
        const r = await post<{ dev_code?: string }>('/auth/otp/request', {
          phone: asciiDigits(phone),
        });
        setStep('otp-code');
        setMsg(r.dev_code ? 'کد توسعه ' + r.dev_code : 'کد ورود پیامکی ارسال شد');
        return;
      }
      if (step === 'otp-code') {
        const t = await post<TokenBundle>('/auth/otp/verify', {
          phone: asciiDigits(phone),
          code: asciiDigits(f.get('code')),
        });
        if (t.role !== 'content_creator') throw Error('این حساب تولیدکننده نیست');
        saveAuth(t);
        location.assign('/');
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
              identifier: asciiDigits(phone),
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
    <section className="creator-auth" aria-label="ورود و عضویت تولیدکنندگان محتوا">
      <div className="creator-auth-intro">
        <span className="creator-auth-kicker">{BRAND.name} · همکاری در تولید محتوا</span>
        <h2>برای تولیدکنندگان محتوا و بلاگرها</h2>
        <p>اینجا فضای مدیریت پروفایل و محتوای شماست. برای شروع، وارد حساب تولیدکننده شوید یا حساب جدید بسازید.</p>
      </div>
    <form className="card stack creator-auth-form" onSubmit={submit}>
      <header className="creator-auth-heading">
        <span className="creator-auth-kicker">پنل تولیدکنندگان</span>
        <h1>{recover ? 'بازیابی رمز تولیدکننده' : titles[step]}</h1>
        <p>{recover ? (recoverySent ? 'کد بازیابی و رمز جدید را وارد کنید.' : 'شماره حساب خود را برای دریافت کد بازیابی وارد کنید.') : descriptions[step]}</p>
      </header>
      <label>
        شماره موبایل
        <input
          className="input"
          type="tel"
          dir="ltr"
          autoComplete="tel"
          required
          readOnly={recover ? recoverySent : step === 'verify' || step === 'password' || step === 'otp-code'}
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
        />
      </label>
      {!recover && (step === 'verify' || step === 'otp-code') && (
        <label>
          {step === 'otp-code' ? 'کد ورود پیامکی' : 'کد پیامکی'}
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
            <span><a href="/terms" target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>قوانین و مقررات</a><label htmlFor="accept-terms"> را خوانده‌ام و می‌پذیرم.</label></span>
          </div>
          {termsError && <p role="alert" className="muted">{termsError}</p>}
        </>
      )}
      {msg && <p role="status" className="creator-auth-message">{msg}</p>}
      {!recover && (step === 'phone' || step === 'password') && msg === 'این ایمیل یا شماره قبلاً ثبت شده است' && (
        <p className="creator-auth-note">اگر قبلاً با این شماره حساب مشتری ساخته‌اید، اتصال آن به پنل تولیدکنندگان فعلاً در دسترس نیست. اگر حساب تولیدکننده دارید، به صفحهٔ ورود برگردید.</p>
      )}
      <button className="btn" disabled={busy || (!recover && step === 'password' && (!acceptTerms || !termsVersion))}>
        {recover ? recoverySent ? 'تغییر رمز' : 'ارسال کد بازیابی' : actions[step]}
      </button>
      {recover ? (
        <button type="button" className="btn ghost" onClick={() => { setRecover(false); setRecoverySent(false); setMsg(''); }}>
          بازگشت به ورود
        </button>
      ) : (
        <>
          {step === 'login' && !otpLoginEnabled && <p className="muted">ورود با کد پیامکی فعلاً فعال نیست.</p>}
          {step === 'login' && <button type="button" className="btn ghost" disabled={busy || !otpLoginEnabled} onClick={() => { setStep('otp-phone'); setMsg(''); }}>
            ورود با کد پیامکی
          </button>}
          {step === 'login' && <button type="button" className="btn ghost" onClick={() => { setRecover(true); setRecoverySent(false); setMsg(''); }}>
            رمز را فراموش کرده‌ام
          </button>}
          <button type="button" className="btn ghost" onClick={() => { setStep(step === 'login' ? 'phone' : 'login'); setTicket(''); setAcceptTerms(false); setMsg(''); }}>
            {step === 'login' ? 'ساخت حساب جدید' : 'بازگشت به ورود'}
          </button>
        </>
      )}
    </form>
    </section>
  );
}
