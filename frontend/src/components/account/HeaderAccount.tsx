'use client';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/lib/useAuth';
import { initials, shortName } from '@/lib/account';
import AccountLogoutButton from '@/components/account/AccountLogoutButton';

export default function HeaderAccount() {
  const auth = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  useEffect(() => {
    if (!auth && open) setOpen(false);
  }, [auth, open]);

  if (!auth) {
    return (
      <Link className="btn sm secondary header-account-login" href="/login" aria-label="ورود / ثبت‌نام">
        <span className="hide-mobile">ورود / ثبت‌نام</span>
        <svg className="show-mobile-only" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
          <circle cx="12" cy="8" r="3.5" /><path d="M5 20a7 7 0 0 1 14 0" />
        </svg>
      </Link>
    );
  }

  return (
    <div className="header-account" ref={ref}>
      <button
        type="button"
        className={`header-account-btn ${open ? 'is-open' : ''}`}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`${shortName(auth.full_name)}، منوی حساب`}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="header-avatar" aria-hidden>{initials(auth.full_name)}</span>
        <span className="header-account-name">{shortName(auth.full_name)}</span>
        <span className="header-account-caret" aria-hidden>
          <svg viewBox="0 0 12 8" width="10" height="7" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
            <path d="M1.5 1.5 L6 6 L10.5 1.5" />
          </svg>
        </span>
      </button>
      {open && (
        <div className="header-account-menu card" role="menu">
          <Link role="menuitem" href="/account" onClick={() => setOpen(false)}>حساب من</Link>
          <Link role="menuitem" href="/account/orders" onClick={() => setOpen(false)}>سفارش‌ها</Link>
          <Link role="menuitem" href="/account/support" onClick={() => setOpen(false)}>تیکت‌ها</Link>
          <Link role="menuitem" href="/account/wishlist" onClick={() => setOpen(false)}>علاقه‌مندی‌ها</Link>
          <div className="header-account-sep" role="separator" />
          <AccountLogoutButton onDone={() => setOpen(false)} />
        </div>
      )}
    </div>
  );
}
