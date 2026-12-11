'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import Msg from '@/components/Msg';
import Tabs from '@/components/Tabs';
import DemoCode from '@/components/DemoCode';
import { asciiDigits, useSignupConfig } from '@/components/useSignupConfig';

type Method = 'password' | 'otp';

export default function LoginPage() {
  const router = useRouter();
  const cfg = useSignupConfig();
  const [method, setMethod] = useState<Method>('password');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [phone, setPhone] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [demo, setDemo] = useState('');
  const [left, setLeft] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');
  const [recover, setRecover] = useState(false);
  const [recoverySent, setRecoverySent] = useState(false);
  const [recoveryCode, setRecoveryCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  useEffect(() => { if (left <= 0) return; const h = setTimeout(() => setLeft(left - 1), 1000); return () => clearTimeout(h); }, [left]);

  async function done(t: TokenBundle) { saveAuth(t); router.push('/'); }
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(''); setNotice('');
    try {
      if (recover && !recoverySent) {
        await api('/auth/password/forgot', { method: 'POST', auth: false, body: JSON.stringify({ identifier: asciiDigits(identifier) }) });
        setRecoverySent(true);
        setNotice('اگر این شماره در حساب فروشنده تأیید شده باشد، کد بازیابی پیامک می‌شود.');
      } else if (recover) {
        await api('/auth/password/reset', { method: 'POST', auth: false, body: JSON.stringify({
          identifier: asciiDigits(identifier), code: asciiDigits(recoveryCode), new_password: newPassword,
        }) });
        setRecover(false); setRecoverySent(false); setRecoveryCode(''); setNewPassword(''); setPassword('');
        setNotice('رمز عبور تغییر کرد. حالا با رمز جدید وارد شوید.');
      } else if (method === 'password') {
        await done(await api<TokenBundle>('/auth/login', { method: 'POST', auth: false, body: JSON.stringify({ identifier: asciiDigits(identifier), password }) }));
      } else if (!sent) {
        const r = await api<{ dev_code?: string }>('/auth/vendor/otp/request', { method: 'POST', auth: false, body: JSON.stringify({ phone: asciiDigits(phone) }) });
        setSent(true); setLeft(60);
        setDemo(r.dev_code || '');
        if (r.dev_code) setCode(r.dev_code);
      } else {
        await done(await api<TokenBundle>('/auth/vendor/otp/verify', { method: 'POST', auth: false, body: JSON.stringify({ phone: asciiDigits(phone), code: asciiDigits(code) }) }));
      }
    } catch (ex) {
      setErr((ex as Error).message);
    } finally { setBusy(false); }
  }
  const otpOk = !!cfg?.phone_signup_enabled;
  return (
    <div className="card stack vp-auth">
      <h1 style={{ margin: 0 }}>ورود فروشندگان</h1>
      <p className="muted" style={{ margin: 0 }}>با شماره موبایل حساب فروشندگی وارد شوید.</p>
      {!recover && <Tabs<Method> label="روش ورود" value={method} onChange={(m) => { setMethod(m); setErr(''); setNotice(''); }}
        options={[{ key: 'password', label: 'رمز عبور' }, { key: 'otp', label: 'کد پیامکی', disabled: cfg !== null && !otpOk, hint: cfg?.message_fa || 'ورود با پیامک موقتاً در دسترس نیست' }]} />}
      <form className="stack" onSubmit={submit}>
        {recover ? (
          <>
            <div><label className="label" htmlFor="recovery-phone">شماره موبایل</label>
              <input id="recovery-phone" className="input" dir="ltr" type="tel" inputMode="tel" autoComplete="tel" placeholder="09xxxxxxxxx" value={identifier} readOnly={recoverySent} onChange={(e) => setIdentifier(e.target.value)} required /></div>
            {recoverySent && <>
              <div><label className="label" htmlFor="recovery-code">کد بازیابی پیامکی</label>
                <input id="recovery-code" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code" value={recoveryCode} onChange={(e) => setRecoveryCode(e.target.value)} required /></div>
              <div><label className="label" htmlFor="new-password">رمز جدید</label>
                <input id="new-password" className="input" type="password" autoComplete="new-password" minLength={8} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required /></div>
            </>}
          </>
        ) : method === 'password' ? (
          <>
            <div><label className="label" htmlFor="id">شماره موبایل</label>
              <input id="id" className="input" dir="ltr" autoComplete="username" autoCapitalize="none" spellCheck={false} placeholder="09xxxxxxxxx" aria-describedby="id-hint" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required />
              <small id="id-hint" className="muted">حساب‌های قدیمی می‌توانند ایمیل حساب را وارد کنند.</small></div>
            <div><label className="label" htmlFor="pw">رمز عبور</label>
              <input id="pw" className="input" dir="ltr" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
          </>
        ) : (
          <>
            <div><label className="label" htmlFor="ph">شماره موبایل</label>
              <input id="ph" className="input" dir="ltr" type="tel" inputMode="tel" autoComplete="tel" placeholder="09xxxxxxxxx" value={phone} disabled={sent} onChange={(e) => setPhone(e.target.value)} required /></div>
            {sent && <DemoCode code={demo} />}
            {sent && (
              <div><label className="label" htmlFor="code">کد ورود</label>
                <input id="code" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required />
                <small className="muted">اگر این شماره در حساب شما تأیید شده باشد، کد پیامک می‌شود.</small></div>
            )}
          </>
        )}
        <Msg kind="err" text={err} />
        {notice && <p className="muted" role="status">{notice}</p>}
        <button className="btn block" disabled={busy}>{busy ? 'لطفاً صبر کنید…' : recover ? recoverySent ? 'تغییر رمز' : 'ارسال کد بازیابی' : method === 'otp' && !sent ? 'دریافت کد' : 'ورود'}</button>
        {recover ? <button type="button" className="btn secondary" disabled={busy} onClick={() => { setRecover(false); setRecoverySent(false); setRecoveryCode(''); setNewPassword(''); setNotice(''); setErr(''); }}>بازگشت به ورود</button> : method === 'password' && <button type="button" className="btn secondary" disabled={busy} onClick={() => { setRecover(true); setRecoverySent(false); setNotice(''); setErr(''); }}>رمز را فراموش کرده‌ام</button>}
        {!recover && method === 'otp' && sent && (
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <button type="button" className="btn secondary sm" disabled={left > 0 || busy} onClick={() => { setSent(false); setCode(''); setDemo(''); }}>{left > 0 ? `ارسال دوباره (${left.toLocaleString('fa-IR')})` : 'ارسال دوباره / تغییر شماره'}</button>
          </div>
        )}
      </form>
      <p className="muted" style={{ margin: 0 }}>حساب ندارید؟ <Link href="/signup" style={{ textDecoration: 'underline' }}>ثبت‌نام فروشنده</Link></p>
    </div>
  );
}
