'use client';
import { isSuperAdmin } from '@/lib/roles';
import { BRAND } from '@/lib/brand';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, saveAuth, TokenBundle } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

export default function LoginPage() {
  const router = useRouter();
  const toast = useToast();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    try { setExpired(new URLSearchParams(window.location.search).get('expired') === '1'); } catch { /* ignore */ }
  }, []);

  function nextPath(): string {
    try {
      const n = new URLSearchParams(window.location.search).get('next') || '';
      // only same-site relative paths
      if (n.startsWith('/') && !n.startsWith('//') && !n.startsWith('/login')) return n;
    } catch { /* ignore */ }
    return '/';
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      // Admin-only login: the server refuses non-admin accounts and issues no tokens for them.
      const tokens = await api<TokenBundle>('/auth/admin/login', {
        method: 'POST', auth: false,
        body: JSON.stringify({ email, password }),
      });
      if (!isSuperAdmin(tokens.role)) {
        saveAuth(null);
        toast.push('این حساب دسترسی مدیریت ندارد', 'danger');
        return;
      }
      saveAuth(tokens);
      toast.push('خوش آمدید', 'ok');
      router.push(nextPath());
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card stack fade-up" style={{ maxWidth: 420, margin: '0 auto' }} onSubmit={submit}>
      <h1 style={{ margin: 0 }}>{t.nav.login}</h1>
      <p className="muted" style={{ margin: 0 }}>وارد حساب {BRAND.name} شوید</p>
      {expired ? <p className="badge danger" role="status" style={{ margin: 0 }}>نشست شما منقضی شده است. لطفاً دوباره وارد شوید.</p> : null}
      <label className="label" htmlFor="email">{t.auth.email}</label>
      <input id="email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      <label className="label" htmlFor="pass">{t.auth.password}</label>
      <input id="pass" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      <button className="btn lg block" type="submit" disabled={busy}>{t.auth.submit_login}</button>
    </form>
  );
}
