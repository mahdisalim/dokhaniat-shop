'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import Msg from '@/components/Msg';
import Steps from '@/components/Steps';
import Tabs from '@/components/Tabs';
import { asciiDigits, useSignupConfig } from '@/components/useSignupConfig';

type Pending = { dev_code?: string; expires_in_sec: number; resend_after_sec?: number };
type Method = 'email' | 'phone';

/** Step 1: a normal account on the core auth service (same endpoints as the storefront signup),
 *  with email or mobile + one-time code. Step 2: the onboarding wizard. */
export default function SignupPage() {
  const router = useRouter();
  const cfg = useSignupConfig();
  const [method, setMethod] = useState<Method>('email');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [show, setShow] = useState(false);
  const [left, setLeft] = useState(0);
  useEffect(() => { if (left <= 0) return; const h = setTimeout(() => setLeft(left - 1), 1000); return () => clearTimeout(h); }, [left]);

  const phoneOk = !!cfg?.phone_signup_enabled;
  const ident = () => (method === 'email' ? { email } : { phone: asciiDigits(phone) });
  const target = method === 'email' ? email : phone;

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const r = await api<Pending>('/auth/register', { method: 'POST', auth: false, body: JSON.stringify({ ...ident(), password, full_name: fullName }) });
      setPending(r);
      setLeft(r.resend_after_sec ?? 60);
      if (r.dev_code) setCode(r.dev_code);
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  }
  async function resend() {
    setBusy(true); setErr('');
    try {
      const r = await api<Pending>('/auth/register/resend', { method: 'POST', auth: false, body: JSON.stringify(ident()) });
      setLeft(r.resend_after_sec ?? 60);
      if (r.dev_code) setCode(r.dev_code);
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  }
  async function verify(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const t = await api<TokenBundle>('/auth/register/verify', { method: 'POST', auth: false, body: JSON.stringify({ ...ident(), code: asciiDigits(code), full_name: fullName }) });
      saveAuth(t);
      router.push('/apply');
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="card stack vp-auth">
      <Steps current={0} />
      <h1 style={{ margin: 0 }}>ثبت‌نام فروشنده</h1>
      <p className="muted" style={{ margin: 0 }}>اول یک حساب کاربری بسازید؛ بعد اطلاعات فروشگاه و مدارک را در چند مرحلهٔ کوتاه کامل می‌کنید و پس از تأیید مدیر فروش را شروع می‌کنید.</p>
      {!pending ? (
        <form className="stack" onSubmit={start}>
          <Tabs<Method> label="روش ثبت‌نام" value={method} onChange={(m) => { setMethod(m); setErr(''); }}
            options={[{ key: 'email', label: 'ایمیل' }, { key: 'phone', label: 'شماره موبایل', disabled: cfg !== null && !phoneOk, hint: cfg?.phone_message_fa }]} />
          {cfg && !phoneOk && <small className="muted">{cfg.phone_message_fa || 'ثبت‌نام با موبایل به‌زودی فعال می‌شود.'}</small>}
          <div><label className="label" htmlFor="n">نام و نام خانوادگی</label>
            <input id="n" className="input" autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} required /></div>
          {method === 'email' ? (
            <div><label className="label" htmlFor="e">ایمیل</label>
              <input id="e" className="input" dir="ltr" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
          ) : (
            <div><label className="label" htmlFor="m">شماره موبایل</label>
              <input id="m" className="input" dir="ltr" type="tel" inputMode="tel" autoComplete="tel" placeholder="09xxxxxxxxx" value={phone} onChange={(e) => setPhone(e.target.value)} required /></div>
          )}
          <div><label className="label" htmlFor="p">رمز عبور</label>
            <div className="row" style={{ flexWrap: 'nowrap' }}>
              <input id="p" className="input" dir="ltr" type={show ? 'text' : 'password'} autoComplete="new-password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required aria-describedby="p-hint" />
              <button type="button" className="btn secondary sm" onClick={() => setShow(!show)} aria-pressed={show}>{show ? 'پنهان' : 'نمایش'}</button>
            </div>
            <small id="p-hint" className="muted">حداقل ۸ کاراکتر</small></div>
          <Msg kind="err" text={err} />
          <button className="btn block" disabled={busy}>{busy ? 'در حال ارسال…' : method === 'email' ? 'دریافت کد تأیید با ایمیل' : 'دریافت کد تأیید با پیامک'}</button>
        </form>
      ) : (
        <form className="stack" onSubmit={verify}>
          <Msg kind="ok" text={`کد تأیید به ${target} ارسال شد.`} />
          <div><label className="label" htmlFor="c">کد تأیید</label>
            <input id="c" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required /></div>
          <Msg kind="err" text={err} />
          <button className="btn block" disabled={busy}>{busy ? 'در حال بررسی…' : 'تأیید و ادامه'}</button>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <button type="button" className="btn secondary sm" onClick={resend} disabled={busy || left > 0}>{left > 0 ? `ارسال دوباره (${left.toLocaleString('fa-IR')})` : 'ارسال دوباره کد'}</button>
            <button type="button" className="btn secondary sm" onClick={() => { setPending(null); setCode(''); }}>{method === 'email' ? 'تغییر ایمیل' : 'تغییر شماره'}</button>
          </div>
        </form>
      )}
      <p className="muted" style={{ margin: 0 }}>قبلاً حساب دارید؟ <Link href="/login" style={{ textDecoration: 'underline' }}>وارد شوید</Link> و ثبت‌نام فروشگاه را ادامه دهید.</p>
    </div>
  );
}
