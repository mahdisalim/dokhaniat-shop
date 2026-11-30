'use client';
import { FormEvent, useState } from 'react';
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
export default function Login() {
  const [step, setStep] = useState<Step>('login'),
    [phone, setPhone] = useState(''),
    [ticket, setTicket] = useState(''),
    [msg, setMsg] = useState(''),
    [busy, setBusy] = useState(false);
  const post = <T,>(path: string, body: unknown) =>
    api<T>(path, { method: 'POST', auth: false, body: JSON.stringify(body) });
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setMsg('');
    try {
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
      <h1>{titles[step]}</h1>
      <label>
        شماره موبایل
        <input
          className="input"
          type="tel"
          dir="ltr"
          autoComplete="tel"
          required
          readOnly={step === 'verify' || step === 'password'}
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
        />
      </label>
      {step === 'verify' && (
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
      {(step === 'password' || step === 'login') && (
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
      <p role="status">{msg}</p>
      <button className="btn" disabled={busy}>
        {actions[step]}
      </button>
      <button
        type="button"
        className="btn ghost"
        onClick={() => {
          setStep(step === 'login' ? 'phone' : 'login');
          setTicket('');
          setMsg('');
        }}
      >
        {step === 'login' ? 'ساخت حساب جدید' : 'بازگشت به ورود'}
      </button>
    </form>
  );
}
