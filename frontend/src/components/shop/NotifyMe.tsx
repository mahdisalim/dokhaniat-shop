'use client';
/** «موجود شد خبرم کن»: email or mobile, stored server-side; sent when the item is back in stock. */
import { useState } from 'react';
import { api } from '@/lib/api';
import { useToast } from '@/context/ToastContext';

type Target = { productId: number; categoryId?: never } | { categoryId: number; productId?: never };

export default function NotifyMe({ productId, categoryId, compact = false, onDone }: Target & { compact?: boolean; onDone?: () => void }) {
  const target = categoryId === undefined ? `products/${productId}` : `categories/${categoryId}`;
  const toast = useToast();
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const v = value.trim();
    if (!v) { toast.push('ایمیل یا شماره موبایل را وارد کنید', 'danger'); return; }
    setBusy(true);
    try {
      const body = v.includes('@') ? { email: v } : { phone: v };
      const r = await api<{ ok: boolean; message_fa?: string }>(`/catalog/${target}/notify-me`, {
        method: 'POST', body: JSON.stringify(body), auth: false,
      });
      const msg = r.message_fa || 'ثبت شد. به‌محض موجود شدن خبرتان می‌کنیم.';
      setDone(msg);
      toast.push(msg, 'ok');
      onDone?.();
    } catch (err: any) {
      toast.push(String(err.message || err), 'danger');
    } finally {
      setBusy(false);
    }
  }

  if (done) return <div className="notify-me" role="status"><span>✓ {done}</span></div>;
  return (
    <div className="notify-me">
      {!compact && <strong>موجود شد خبرم کن</strong>}
      {!compact && <span className="muted" style={{ fontSize: 13 }}>ایمیل یا شماره موبایل‌تان را بگذارید تا به‌محض موجود شدن خبرتان کنیم.</span>}
      <form onSubmit={submit}>
        <label className="sr-only" htmlFor={`notify-${target}`}>ایمیل یا شماره موبایل</label>
        <input id={`notify-${target}`} className="input" dir="ltr" inputMode="email" autoComplete="email"
          placeholder="ایمیل یا ۰۹۱۲…" value={value} onChange={(e) => setValue(e.target.value)} maxLength={254} />
        <button type="submit" className="btn sm" disabled={busy}>{busy ? '…' : 'خبرم کن'}</button>
      </form>
    </div>
  );
}
