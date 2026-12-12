'use client';
import { useEffect, useState } from 'react';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import { getGuestToken, setGuestToken } from '@/lib/guest';
import { useToast } from '@/context/ToastContext';
import { asciiDigits } from '@/lib/digits';

export default function OtpForm({ onSuccess, phoneOk }: { onSuccess?: () => void; phoneOk: boolean }) {
  const toast = useToast();
  const [identifier, setIdentifier] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState(0);
  const [devCode, setDevCode] = useState('');

  useEffect(() => {
    if (left <= 0) return;
    const t = setTimeout(() => setLeft((x) => x - 1), 1000);
    return () => clearTimeout(t);
  }, [left]);

  async function mergeGuest() {
    const token = getGuestToken();
    if (!token) return;
    try {
      await api('/orders/cart/merge-guest', { method: 'POST', headers: { 'X-Guest-Token': token } });
      setGuestToken(token); // keep until cleared
    } catch { /* ignore empty */ }
  }

  async function requestCode() {
    setBusy(true);
    try {
      const r = await api<{ ok: boolean; resend_after_sec?: number; dev_code?: string }>('/auth/otp/request', {
        method: 'POST', auth: false, body: JSON.stringify({ identifier: asciiDigits(identifier), purpose: 'login' }),
      });
      setSent(true);
      setLeft(r.resend_after_sec ?? 60);
      setDevCode(r.dev_code ?? '');
      setCode(r.dev_code ?? '');
      toast.push('کد ارسال شد', 'ok');
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function verify(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const tokens = await api<TokenBundle>('/auth/otp/verify', {
        method: 'POST', auth: false, body: JSON.stringify({ identifier: asciiDigits(identifier), code: asciiDigits(code), purpose: 'login' }),
      });
      saveAuth(tokens);
      await mergeGuest();
      toast.push('وارد شدید', 'ok');
      onSuccess?.();
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={verify}>
      <label className="label" htmlFor="otp-identifier">{phoneOk ? 'ایمیل یا شماره موبایل' : 'ایمیل'}</label>
      <input id="otp-identifier" className="input" dir="ltr" autoComplete="username"
        type={phoneOk ? 'text' : 'email'} value={identifier} readOnly={sent}
        onChange={(e) => setIdentifier(e.target.value)} required />
      {!sent ? (
        <button type="button" className="btn" disabled={busy || !identifier.trim()} onClick={requestCode}>دریافت کد</button>
      ) : (
        <>
          <label className="label" htmlFor="otp-code">کد یک‌بارمصرف</label>
          <input id="otp-code" className="input" dir="ltr" autoComplete="one-time-code" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required />
          {devCode && <p className="muted" style={{ fontSize: 12 }}>DevLog: {devCode}</p>}
          <button className="btn" type="submit" disabled={busy}>ورود</button>
          <button type="button" className="btn ghost sm" disabled={left > 0 || busy} onClick={requestCode}>
            {left > 0 ? `ارسال مجدد (${left})` : 'ارسال مجدد'}
          </button>
          <button type="button" className="chip" disabled={busy} onClick={() => setSent(false)}>تغییر شماره یا ایمیل</button>
        </>
      )}
    </form>
  );
}
