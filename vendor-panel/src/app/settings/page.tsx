'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ApiError, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Loading } from '@/components/States';
import { asciiDigits } from '@/components/useSignupConfig';
import type { NotifySettings } from '@/lib/notify';

/** Optional notification email (verified by code) + which notification types also go by email.
 *  In-app is always on. Non-OTP SMS and email each follow their platform-wide switches. */
export default function SettingsPage() {
  const { profile, loading, error } = useVendor();
  const [s, setS] = useState<NotifySettings | null>(null);
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!profile) return;
    vapi<NotifySettings>('/me/notification-settings').then((r) => { setS(r); setEmail(r.email); }).catch((e) => setErr((e as Error).message));
  }, [profile]);

  async function run(fn: () => Promise<NotifySettings>, ok: string) {
    setBusy(true); setErr(''); setMsg('');
    try { const r = await fn(); setS(r); setEmail(r.email); setMsg(ok); }
    catch (e) {
      const ex = e as ApiError;
      setErr(ex.code === 'email_unavailable' ? 'ارسال ایمیل فعلاً در دسترس نیست؛ لطفاً بعداً تلاش کنید.' : ex.message);
    } finally { setBusy(false); }
  }
  const saveEmail = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      const r = await vapi<NotifySettings>('/me/notification-email', { method: 'PUT', body: JSON.stringify({ email: email.trim() }) });
      return r;
    }, s?.email_sending_available ? 'کد تأیید به ایمیل شما ارسال شد.' : 'ایمیل ذخیره شد. تأیید آن پس از فعال شدن سامانهٔ ایمیل ممکن است.');
  };
  const verify = (e: React.FormEvent) => {
    e.preventDefault();
    run(() => vapi<NotifySettings>('/me/notification-email/verify', { method: 'POST', body: JSON.stringify({ code: asciiDigits(code) }) }), 'ایمیل تأیید شد.');
  };
  const resend = () => run(() => vapi<NotifySettings>('/me/notification-email/resend', { method: 'POST' }), 'کد تازه ارسال شد.');
  const remove = () => run(() => vapi<NotifySettings>('/me/notification-email', { method: 'DELETE' }), 'ایمیل حذف شد.');
  const toggle = (key: string, on: boolean) => run(() => vapi<NotifySettings>('/me/notification-settings/prefs', { method: 'PUT', body: JSON.stringify({ email: { [key]: on } }) }), 'تنظیمات ذخیره شد.');

  if (loading || !profile || !s) return <><Msg kind="err" text={error || err} /><Loading /></>;
  const changed = email.trim().toLowerCase() !== s.email;
  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>تنظیمات اعلان‌ها</h1>
      <p className="muted" style={{ margin: 0 }}>اعلان‌ها همیشه داخل پنل (<Link href="/notifications" style={{ textDecoration: 'underline' }}>صندوق اعلان‌ها</Link>) می‌آیند. {s.sms_non_otp_enabled ? 'پیامک اعلان برای موبایل ثبت‌شده هم فعال است.' : 'پیامک اعلان فعلاً خاموش است.'} اگر بخواهید، برای هر نوع اعلان ایمیل هم دریافت کنید.</p>
      <Msg kind="ok" text={msg} />
      <Msg kind="err" text={err} />

      <section className="card stack" aria-labelledby="em-h">
        <h2 id="em-h" style={{ margin: 0, fontSize: '1.1rem' }}>ایمیل اعلان‌ها <span className="muted" style={{ fontWeight: 400 }}>(اختیاری)</span></h2>
        {!s.email_sending_available && <div className="vp-banner warn" role="status">{s.email_message_fa}</div>}
        <form className="stack" onSubmit={saveEmail}>
          <div><label className="label" htmlFor="em">ایمیل</label>
            <input id="em" className="input" dir="ltr" type="email" autoComplete="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" required /></div>
          {s.email && !changed && (
            <div className="row" style={{ gap: '.5rem' }}>
              <span className={`vp-pill ${s.email_verified ? 'approved' : 'submitted'}`}>{s.email_verified ? 'تأیید شده' : 'تأیید نشده'}</span>
              {!s.email_verified && !s.email_sending_available && <small className="muted">ایمیل‌ها تا تأیید ارسال نمی‌شوند.</small>}
            </div>
          )}
          <div className="row">
            {(changed || !s.email) && <button className="btn" disabled={busy || !email.trim()}>{s.email_sending_available ? 'ذخیره و ارسال کد تأیید' : 'ذخیرهٔ ایمیل'}</button>}
            {s.email && !changed && !s.email_verified && s.email_sending_available && <button type="button" className="btn secondary" onClick={resend} disabled={busy}>ارسال دوبارهٔ کد</button>}
            {s.email && !changed && <button type="button" className="btn secondary" onClick={remove} disabled={busy}>حذف ایمیل</button>}
          </div>
        </form>
        {s.email && !changed && !s.email_verified && s.email_sending_available && (
          <form className="stack" onSubmit={verify}>
            <div><label className="label" htmlFor="ec">کد تأیید ایمیل</label>
              <input id="ec" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required /></div>
            <button className="btn" disabled={busy || !code}>تأیید ایمیل</button>
          </form>
        )}
      </section>

      <section className="card stack" aria-labelledby="pr-h">
        <h2 id="pr-h" style={{ margin: 0, fontSize: '1.1rem' }}>کدام اعلان‌ها با ایمیل هم بیاید؟</h2>
        <ul className="vp-prefs">
          {s.groups.map((g) => (
            <li key={g.key}>
              <label className="vp-check vp-pref">
                <input type="checkbox" checked={g.email} disabled={busy} onChange={(e) => toggle(g.key, e.target.checked)} aria-describedby={`h-${g.key}`} />
                <span><b>{g.label_fa}</b><small id={`h-${g.key}`} className="muted">{g.hint_fa} داخل پنل{g.sms ? ' + پیامک' : ''}: همیشه.{g.email && !s.email_verified ? ' ایمیل پس از تأیید ایمیل ارسال می‌شود.' : ''}</small></span>
              </label>
            </li>
          ))}
        </ul>
        {!s.sms_phone && <small className="muted">برای دریافت پیامک، موبایل فروشگاه را در <Link href="/onboarding?step=store" style={{ textDecoration: 'underline' }}>اطلاعات فروشگاه</Link> وارد کنید.</small>}
      </section>
    </div>
  );
}
