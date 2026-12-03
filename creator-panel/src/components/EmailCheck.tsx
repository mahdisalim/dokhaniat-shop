'use client';
import { FormEvent, useEffect, useState } from 'react';
import { api } from '@/lib/api';

type Identity = {
  email: string | null;
  email_verified: boolean;
  phone_verified: boolean;
};
export default function EmailCheck({
  onVerified,
}: {
  onVerified: (verified: boolean) => void;
}) {
  const [user, setUser] = useState<Identity>(),
    [email, setEmail] = useState(''),
    [pending, setPending] = useState(false),
    [code, setCode] = useState(''),
    [msg, setMsg] = useState(''),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    api<Identity>('/auth/me')
      .then((u) => {
        setUser(u);
        setEmail(u.email || '');
        onVerified(u.email_verified);
      })
      .catch((e) => setMsg(e.message));
  }, [onVerified]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg('');
    try {
      if (pending) {
        const u = await api<Identity>('/auth/account/identifiers/verify', {
          method: 'POST',
          body: JSON.stringify({ email, code }),
        });
        setUser(u);
        onVerified(u.email_verified);
        setMsg('ایمیل تأیید شد. اکنون می‌توانید درخواست فعالیت بفرستید.');
      } else {
        const r = await api<{ dev_code?: string }>(
          '/auth/account/identifiers/request',
          { method: 'POST', body: JSON.stringify({ email }) },
        );
        setPending(true);
        setMsg(
          r.dev_code
            ? 'کد توسعه ' + r.dev_code
            : 'کد تأیید به ایمیل شما ارسال شد',
        );
      }
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const percent =
    (user?.phone_verified ? 50 : 0) + (user?.email_verified ? 50 : 0);
  return (
    <section className="card stack">
      <h2>تأیید حساب</h2>
      <label>
        تکمیل حساب · {percent.toLocaleString('fa-IR')}٪{' '}
        <progress max={100} value={percent} />
      </label>
      <p>
        {user?.email_verified
          ? 'شماره موبایل و ایمیل شما تأیید شده‌اند.'
          : 'موبایل در زمان ثبت‌نام تأیید می‌شود. برای تکمیل حساب، ایمیل خود را هم تأیید کنید.'}
      </p>
      {user?.email_verified ? (
        <p dir="ltr">{user.email}</p>
      ) : (
        <form className="stack" onSubmit={submit}>
          <label>
            ایمیل
            <input
              className="input"
              dir="ltr"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              readOnly={pending}
            />
          </label>
          {pending && (
            <label>
              کد تأیید ایمیل
              <input
                className="input"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                inputMode="numeric"
                autoComplete="one-time-code"
                required
              />
            </label>
          )}
          <button className="btn" disabled={busy}>
            {pending ? 'تأیید ایمیل' : 'ارسال کد ایمیل'}
          </button>
          {pending && (
            <button
              type="button"
              className="btn ghost"
              onClick={() => {
                setPending(false);
                setCode('');
                setMsg('');
              }}
            >
              تغییر ایمیل یا ارسال دوباره
            </button>
          )}
        </form>
      )}
      <p role="status">{msg}</p>
    </section>
  );
}
