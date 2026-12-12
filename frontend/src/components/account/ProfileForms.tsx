'use client';
import { bev } from '@/lib/brand';
import { useEffect, useState } from 'react';
import { api, loadAuth, saveAuth, Me, TokenBundle } from '@/lib/api';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import CodeForm from '@/components/auth/CodeForm';
import { useCountdown } from '@/components/auth/useCountdown';
import { asciiDigits } from '@/lib/digits';

export default function ProfileForms() {
  const toast = useToast();
  const [me, setMe] = useState<Me | null>(null);
  const [busy, setBusy] = useState(false);
  const [fullName, setFullName] = useState('');
  const [addKind, setAddKind] = useState<'email' | 'phone' | null>(null);
  const [addValue, setAddValue] = useState('');
  const [code, setCode] = useState('');
  const [devCode, setDevCode] = useState('');
  const [codeSent, setCodeSent] = useState(false);
  const { left, setLeft } = useCountdown(0);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');

  function refresh() {
    return api<Me>('/auth/me').then((m) => {
      setMe(m);
      setFullName(m.full_name || '');
      const auth = loadAuth();
      if (auth && m.full_name && auth.full_name !== m.full_name) {
        const next: TokenBundle = { ...auth, full_name: m.full_name };
        saveAuth(next);
        window.dispatchEvent(new Event(bev('auth')));
      }
    });
  }

  useEffect(() => { refresh().catch(() => {}); }, []);
  // Phone verification waits for SMS (Kavenegar); the button comes back by itself once it is live.
  const [phoneOk, setPhoneOk] = useState(true);
  useEffect(() => {
    api<{ phone_signup_enabled: boolean }>('/auth/signup-config', { auth: false })
      .then((c) => setPhoneOk(!!c.phone_signup_enabled)).catch(() => {});
  }, []);

  async function saveName(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const updated = await api<Me>('/auth/account/profile', { method: 'PATCH', body: JSON.stringify({ full_name: fullName }) });
      setMe(updated);
      setFullName(updated.full_name || '');
      const auth = loadAuth();
      if (auth) {
        saveAuth({ ...auth, full_name: updated.full_name });
        window.dispatchEvent(new Event(bev('auth')));
      }
      toast.push('نام ذخیره شد', 'ok');
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function requestAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!addKind) return;
    setBusy(true);
    try {
      const value = asciiDigits(addValue);
      const body = addKind === 'email' ? { email: value } : { phone: value };
      const r = await api<{ dev_code?: string; expires_in_sec: number }>('/auth/account/identifiers/request', {
        method: 'POST', body: JSON.stringify(body),
      });
      setCodeSent(true);
      setLeft(r.expires_in_sec || 300);
      setDevCode(r.dev_code || '');
      if (r.dev_code) setCode(r.dev_code);
      toast.push('کد تأیید ارسال شد', 'ok');
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function verifyAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!addKind) return;
    setBusy(true);
    try {
      const value = asciiDigits(addValue);
      const normalizedCode = asciiDigits(code);
      const body = addKind === 'email' ? { email: value, code: normalizedCode } : { phone: value, code: normalizedCode };
      const updated = await api<Me>('/auth/account/identifiers/verify', { method: 'POST', body: JSON.stringify(body) });
      setMe(updated);
      setAddKind(null);
      setAddValue('');
      setCode('');
      setCodeSent(false);
      toast.push('شناسه اضافه شد', 'ok');
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  async function savePassword(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const body: { new_password: string; current_password?: string } = { new_password: newPassword };
      if (me?.has_password) body.current_password = currentPassword;
      const r = await api<{ message: string } & Partial<TokenBundle>>('/auth/account/password', { method: 'POST', body: JSON.stringify(body) });
      // #10: other devices are signed out; keep this one with the fresh tokens.
      if (r.access_token && r.refresh_token) {
        const cur = loadAuth();
        saveAuth({ ...(cur || {}), access_token: r.access_token, refresh_token: r.refresh_token,
          role: r.role || cur?.role || 'customer', user_id: r.user_id || cur?.user_id || 0,
          full_name: r.full_name ?? cur?.full_name ?? '' } as TokenBundle);
      }
      toast.push(r.message || 'رمز ذخیره شد', 'ok');
      setCurrentPassword('');
      setNewPassword('');
      await refresh();
    } catch (ex: any) {
      toast.push(String(ex.message || ex), 'danger');
    } finally {
      setBusy(false);
    }
  }

  if (!me) return <div className="card skeleton" style={{ height: 220 }} />;

  const canAddEmail = !me.email || !me.email_verified;
  const phoneNeedsVerify = !me.phone || !me.phone_verified;
  const canAddPhone = phoneNeedsVerify && phoneOk;

  return (
    <div className="stack" style={{ maxWidth: 640 }}>
      <section className="card stack">
        <h2 className="account-section-title">نام نمایشی</h2>
        <form className="stack" onSubmit={saveName}>
          <label className="label" htmlFor="full-name">{t.auth.full_name}</label>
          <input id="full-name" className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} required maxLength={255} />
          <button className="btn sm" type="submit" disabled={busy}>ذخیره نام</button>
        </form>
      </section>

      <section className="card stack">
        <h2 className="account-section-title">{t.account.identifiers}</h2>
        <div className="stack" style={{ gap: 10 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <div>
              <div className="muted" style={{ fontSize: 12 }}>{t.auth.email}</div>
              <div dir="ltr">{me.email || t.account.not_set}</div>
            </div>
            {me.email
              ? <span className={`badge ${me.email_verified ? 'ok' : 'accent'}`}>{me.email_verified ? t.account.verified : t.account.unverified}</span>
              : null}
          </div>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <div>
              <div className="muted" style={{ fontSize: 12 }}>{t.auth.phone}</div>
              <div dir="ltr">{me.phone || t.account.not_set}</div>
            </div>
            {me.phone
              ? <span className={`badge ${me.phone_verified ? 'ok' : 'accent'}`}>{me.phone_verified ? t.account.verified : t.account.unverified}</span>
              : null}
          </div>
        </div>

        {(canAddEmail || canAddPhone) && !addKind && (
          <div className="row">
            {canAddEmail && <button type="button" className="btn secondary sm" onClick={() => { setAddKind('email'); setCodeSent(false); setAddValue(''); }}>{t.account.add_email}</button>}
            {canAddPhone && <button type="button" className="btn secondary sm" onClick={() => { setAddKind('phone'); setCodeSent(false); setAddValue(''); }}>{t.account.add_phone}</button>}
          </div>
        )}
        {phoneNeedsVerify && !phoneOk && (
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>تأیید شماره موبایل به‌زودی فعال می‌شود.</p>
        )}

        {addKind && !codeSent && (
          <form className="stack" onSubmit={requestAdd}>
            <label className="label" htmlFor="add-id">{addKind === 'email' ? t.auth.email : t.auth.phone}</label>
            <input id="add-id" className="input" dir="ltr" value={addValue} onChange={(e) => setAddValue(e.target.value)} required
              placeholder={addKind === 'email' ? 'name@example.com' : '09xxxxxxxxx'} />
            <div className="row">
              <button className="btn" type="submit" disabled={busy}>{t.auth.send_code}</button>
              <button type="button" className="btn secondary" onClick={() => setAddKind(null)}>انصراف</button>
            </div>
          </form>
        )}
        {addKind && codeSent && (
          <CodeForm
            code={code} setCode={setCode} devCode={devCode || undefined} left={left}
            onResend={() => requestAdd({ preventDefault() {} } as React.FormEvent)}
            onSubmit={verifyAdd} busy={busy} submitLabel={t.auth.verify}
          />
        )}
      </section>

      <section className="card stack">
        <h2 className="account-section-title">{me.has_password ? t.auth.change_password : t.auth.set_password}</h2>
        {!me.has_password && (
          <p className="muted" style={{ margin: 0 }}>برای ورود با رمز عبور، ابتدا یک رمز تعیین کنید.</p>
        )}
        <form className="stack" onSubmit={savePassword}>
          {me.has_password && (
            <>
              <label className="label" htmlFor="cur">{t.auth.current_password}</label>
              <input id="cur" className="input" type="password" autoComplete="current-password" value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)} required />
            </>
          )}
          <label className="label" htmlFor="npw">{t.auth.new_password}</label>
          <input id="npw" className="input" type="password" autoComplete="new-password" minLength={8}
            value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required />
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>{t.auth.min8}</p>
          <button className="btn" type="submit" disabled={busy}>{t.auth.save_password}</button>
        </form>
      </section>
    </div>
  );
}
