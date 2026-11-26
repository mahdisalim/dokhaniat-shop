'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import Msg from '@/components/Msg';

export default function LoginPage() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const t = await api<TokenBundle>('/auth/login', { method: 'POST', auth: false, body: JSON.stringify({ identifier, password }) });
      saveAuth(t);
      router.push('/');
    } catch (ex) {
      setErr((ex as Error).message);
    } finally { setBusy(false); }
  }
  return (
    <div className="card stack vp-auth">
      <h1 style={{ margin: 0 }}>ورود فروشندگان</h1>
      <p className="muted" style={{ margin: 0 }}>با همان حساب کاربری فروشگاه وارد شوید.</p>
      <form className="stack" onSubmit={submit}>
        <div><label className="label" htmlFor="id">ایمیل یا موبایل</label>
          <input id="id" className="input" dir="ltr" autoComplete="username" autoCapitalize="none" spellCheck={false} value={identifier} onChange={(e) => setIdentifier(e.target.value)} required /></div>
        <div><label className="label" htmlFor="pw">رمز عبور</label>
          <input id="pw" className="input" dir="ltr" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
        <Msg kind="err" text={err} />
        <button className="btn block" disabled={busy}>{busy ? 'در حال ورود…' : 'ورود'}</button>
      </form>
      <p className="muted" style={{ margin: 0 }}>حساب ندارید؟ <Link href="/signup" style={{ textDecoration: 'underline' }}>ثبت‌نام فروشنده</Link></p>
    </div>
  );
}
