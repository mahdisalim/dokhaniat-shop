'use client';
import { useEffect, useState } from 'react';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import { getGuestToken, setGuestToken } from '@/lib/guest';
import { useToast } from '@/context/ToastContext';

export default function OtpForm({ onSuccess }: { onSuccess?: () => void }) {
  const toast = useToast();
  const [phone, setPhone] = useState('');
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
      const r = await api<{ ok: boolean; expires_in_sec: number; dev_code?: string }>('/auth/otp/request', {
        method: 'POST', auth: false, body: JSON.stringify({ phone, purpose: 'login' }),
      });
      setSent(true);
      setLeft(r.expires_in_sec || 120);
      if (r.dev_code) { setDevCode(r.dev_code); setCode(r.dev_code); }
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
        method: 'POST', auth: false, body: JSON.stringify({ phone, code, purpose: 'login' }),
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
      <label className="label" htmlFor="otp-phone">موبایل</label>
      <input id="otp-phone" className="input" dir="ltr" placeholder="09xxxxxxxxx" value={phone}
        onChange={(e) => setPhone(e.target.value)} required />
      {!sent ? (
        <button type="button" className="btn" disabled={busy || phone.length < 10} onClick={requestCode}>دریافت کد</button>
      ) : (
        <>
          <label className="label" htmlFor="otp-code">کد پیامک</label>
          <input id="otp-code" className="input" dir="ltr" value={code} onChange={(e) => setCode(e.target.value)} required />
          {devCode && <p className="muted" style={{ fontSize: 12 }}>DevLog: {devCode}</p>}
          <button className="btn" type="submit" disabled={busy}>ورود</button>
          <button type="button" className="btn ghost sm" disabled={left > 0 || busy} onClick={requestCode}>
            {left > 0 ? `ارسال مجدد (${left})` : 'ارسال مجدد'}
          </button>
        </>
      )}
    </form>
  );
}
