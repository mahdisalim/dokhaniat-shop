'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import Msg from '@/components/Msg';
import Steps from '@/components/Steps';
import DemoCode from '@/components/DemoCode';
import { asciiDigits, useSignupConfig } from '@/components/useSignupConfig';

type Pending = { dev_code?: string; expires_in_sec: number; resend_after_sec?: number };
type TermsSummary = { version: string };

/** Step 1: seller account with mobile number + SMS code only (auth /vendor/register). An email for
 *  notifications can be added later in «تنظیمات اعلان‌ها». Step 2: the onboarding wizard. */
export default function SignupPage() {
  const router = useRouter();
  const cfg = useSignupConfig();
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [acceptTerms, setAcceptTerms] = useState(false);
  const [termsVersion, setTermsVersion] = useState('');
  const [termsError, setTermsError] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState('');
  const [demo, setDemo] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [show, setShow] = useState(false);
  const [left, setLeft] = useState(0);
  useEffect(() => { if (left <= 0) return; const h = setTimeout(() => setLeft(left - 1), 1000); return () => clearTimeout(h); }, [left]);
  useEffect(() => {
    let active = true;
    api<TermsSummary>('/auth/terms?persona=vendor', { auth: false })
      .then((terms) => { if (active) { setTermsVersion(terms.version); setTermsError(''); } })
      .catch(() => { if (active) setTermsError('متن قوانین بارگذاری نشد؛ صفحه را تازه‌سازی کنید.'); });
    return () => { active = false; };
  }, []);

  const off = cfg !== null && !cfg.phone_signup_enabled;
  const mobile = () => asciiDigits(phone);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const r = await api<Pending>('/auth/vendor/register', { method: 'POST', auth: false, body: JSON.stringify({ phone: mobile(), password, full_name: fullName, accept_terms: acceptTerms, terms_version: termsVersion }) });
      setPending(r);
      setLeft(r.resend_after_sec ?? 60);
      setDemo(r.dev_code || '');
      if (r.dev_code) setCode(r.dev_code);
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  }
  async function resend() {
    setBusy(true); setErr('');
    try {
      const r = await api<Pending>('/auth/vendor/register/resend', { method: 'POST', auth: false, body: JSON.stringify({ phone: mobile() }) });
      setLeft(r.resend_after_sec ?? 60);
      setDemo(r.dev_code || '');
      if (r.dev_code) setCode(r.dev_code);
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  }
  async function verify(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const t = await api<TokenBundle>('/auth/vendor/register/verify', { method: 'POST', auth: false, body: JSON.stringify({ phone: mobile(), code: asciiDigits(code), full_name: fullName }) });
      saveAuth(t);
      router.push('/apply');
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="card stack vp-auth">
      <Steps current={0} />
      <h1 style={{ margin: 0 }}>ثبت‌نام فروشنده</h1>
      <p className="muted" style={{ margin: 0 }}>با شماره موبایل حساب بسازید؛ بعد اطلاعات فروشگاه و مدارک را در چند مرحلهٔ کوتاه کامل می‌کنید. ایمیل اختیاری است و بعداً در «تنظیمات اعلان‌ها» اضافه می‌شود.</p>
      {off && <Msg kind="err" text={cfg?.message_fa || 'ثبت‌نام فروشندگان موقتاً در دسترس نیست.'} />}
      {!pending ? (
        <form className="stack" onSubmit={start}>
          <div><label className="label" htmlFor="n">نام و نام خانوادگی</label>
            <input id="n" className="input" autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} required /></div>
          <div><label className="label" htmlFor="m">شماره موبایل</label>
            <input id="m" className="input" dir="ltr" type="tel" inputMode="tel" autoComplete="tel" placeholder="09xxxxxxxxx" value={phone} onChange={(e) => setPhone(e.target.value)} required aria-describedby="m-hint" />
            <small id="m-hint" className="muted">کد تأیید به همین شماره پیامک می‌شود و برای ورود هم استفاده می‌شود.</small></div>
          <div><label className="label" htmlFor="p">رمز عبور</label>
            <div className="row" style={{ flexWrap: 'nowrap' }}>
              <input id="p" className="input" dir="ltr" type={show ? 'text' : 'password'} autoComplete="new-password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required aria-describedby="p-hint" />
              <button type="button" className="btn secondary sm" onClick={() => setShow(!show)} aria-pressed={show}>{show ? 'پنهان' : 'نمایش'}</button>
            </div>
            <small id="p-hint" className="muted">حداقل ۸ کاراکتر</small></div>
          <div className="row" style={{ alignItems: 'flex-start', gap: 8 }}>
            <input id="accept-terms" type="checkbox" checked={acceptTerms} onChange={(e) => setAcceptTerms(e.target.checked)} />
            <span><label htmlFor="accept-terms">متن </label><a href="/terms" target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>قوانین و مقررات</a><label htmlFor="accept-terms"> را خوانده‌ام و می‌پذیرم.</label></span>
          </div>
          {termsError && <p role="alert" className="muted">{termsError}</p>}
          <Msg kind="err" text={err} />
          <button className="btn block" disabled={busy || off || !acceptTerms || !termsVersion}>{busy ? 'در حال ارسال…' : 'دریافت کد تأیید با پیامک'}</button>
        </form>
      ) : (
        <form className="stack" onSubmit={verify}>
          <Msg kind="ok" text={`کد تأیید به ${phone} پیامک شد.`} />
          <DemoCode code={demo} />
          <div><label className="label" htmlFor="c">کد تأیید</label>
            <input id="c" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required /></div>
          <Msg kind="err" text={err} />
          <button className="btn block" disabled={busy}>{busy ? 'در حال بررسی…' : 'تأیید و ادامه'}</button>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <button type="button" className="btn secondary sm" onClick={resend} disabled={busy || left > 0}>{left > 0 ? `ارسال دوباره (${left.toLocaleString('fa-IR')})` : 'ارسال دوباره کد'}</button>
            <button type="button" className="btn secondary sm" onClick={() => { setPending(null); setCode(''); setDemo(''); setAcceptTerms(false); }}>تغییر شماره</button>
          </div>
        </form>
      )}
      <p className="muted" style={{ margin: 0 }}>قبلاً حساب دارید؟ <Link href="/login" style={{ textDecoration: 'underline' }}>وارد شوید</Link> و ثبت‌نام فروشگاه را ادامه دهید.</p>
    </div>
  );
}
