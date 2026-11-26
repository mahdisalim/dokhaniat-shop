'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { BRAND } from '@/lib/brand';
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
  useEffect(() => { setAuthed(!!getAuth()); }, [path]);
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
