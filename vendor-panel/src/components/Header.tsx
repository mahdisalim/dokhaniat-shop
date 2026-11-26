'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { BRAND, bk } from '@/lib/brand';
import { clearAuth, getAuth } from '@/lib/api';

const NAV = [
  ['/', 'داشبورد'],
  ['/orders', 'سفارش‌ها'],
  ['/offers', 'پیشنهادهای من'],
  ['/requests', 'درخواست کالای جدید'],
  ['/onboarding', 'فروشگاه و مدارک'],
] as const;

export default function Header() {
  const path = usePathname();
  const router = useRouter();
  const [authed, setAuthed] = useState(false);
  const [dark, setDark] = useState(false);
  useEffect(() => { setAuthed(!!getAuth()); }, [path]);
  useEffect(() => { setDark(document.documentElement.getAttribute('data-theme') === 'dark'); }, []);
  function toggleTheme() {
    const next = dark ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem(bk('theme'), next); } catch { /* private mode */ }
    setDark(!dark);
  }
  return (
    <header className="vp-header">
      <div className="container">
        <Link href="/" className="vp-brand">{BRAND.name}<small>پنل فروشندگان</small></Link>
        {authed && (
          <nav className="vp-nav" aria-label="منوی پنل">
            {NAV.map(([href, label]) => (
              <Link key={href} href={href} className={(href === '/' ? path === '/' : path.startsWith(href)) ? 'active' : ''}>{label}</Link>
            ))}
          </nav>
        )}
        <div className="row" style={{ marginInlineStart: 'auto' }}>
          <button type="button" className="btn ghost sm vp-theme" onClick={toggleTheme} aria-label={dark ? 'حالت روشن' : 'حالت تیره'} title={dark ? 'حالت روشن' : 'حالت تیره'}>
            {dark
              ? <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" /></svg>
              : <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z" /></svg>}
          </button>
          <a className="btn ghost sm" href={BRAND.shopUrl}>فروشگاه</a>
          {authed ? (
            <button className="btn ghost sm" onClick={() => { clearAuth(); setAuthed(false); router.push('/login'); }}>خروج</button>
          ) : (
            <>
              <Link className="btn ghost sm" href="/login">ورود</Link>
              <Link className="btn sm" href="/signup">ثبت‌نام فروشنده</Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
