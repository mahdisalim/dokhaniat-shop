'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { BRAND, bk } from '@/lib/brand';
import { clearAuth, getAuth } from '@/lib/api';
import { creatorApi } from '@/lib/creator';

const walletEnabled = process.env.NEXT_PUBLIC_FEATURE_WALLET === 'true'
  && process.env.NEXT_PUBLIC_FEATURE_WALLET_CREATOR === 'true';
const NAV = [
  ['/', 'خانه'],
  ['/videos', 'ویدیوها'],
  ['/articles', 'مقاله‌ها'],
  ['/affiliate', 'همکاری در فروش'],
  ['/wallet', 'کیف پول'],
  ['/profile', 'تکمیل حساب'],
  ['/notifications', 'اعلان‌ها'],
] as const;

export default function Header() {
  const path = usePathname();
  const [authed, setAuthed] = useState(false);
  const [affiliateEnabled, setAffiliateEnabled] = useState(false);
  const [dark, setDark] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const loginPage = path === '/login';

  useEffect(() => {
    const signedIn = !!getAuth();
    setAuthed(signedIn);
    if (!signedIn) { setAffiliateEnabled(false); return; }
    let live = true;
    creatorApi('/me/affiliate')
      .then(() => { if (live) setAffiliateEnabled(true); })
      .catch(() => { if (live) setAffiliateEnabled(false); });
    return () => { live = false; };
  }, [path]);

  useEffect(() => {
    setDark(document.documentElement.dataset.theme === 'dark');
    const section = path === '/'
      ? 'خانه'
      : NAV.find(([href]) => href !== '/' && (path === href || path.startsWith(href + '/')))?.[1]
        || (loginPage ? 'ورود' : 'پنل تولیدکنندگان');
    document.title = `${section} | ${BRAND.name}`;
  }, [path, loginPage]);

  function toggleTheme() {
    const next = dark ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem(bk('theme'), next); } catch { /* private mode */ }
    setDark(!dark);
  }

  return (
    <header className="vp-header">
      <div className="container">
        <Link href="/" className="vp-brand">
          <img src={BRAND.logo} alt="" width={32} height={32} onError={(event) => { event.currentTarget.hidden = true; }} />
          {BRAND.name}{!loginPage && <small>پنل تولیدکنندگان</small>}
        </Link>
        {!loginPage && authed && (
          <>
            <button type="button" className="btn ghost sm vp-menu-toggle" aria-expanded={menuOpen} aria-controls="creator-nav" onClick={() => setMenuOpen((open) => !open)}>منو</button>
            <nav id="creator-nav" className={`vp-nav ${menuOpen ? 'is-open' : ''}`} aria-label="منوی پنل" onKeyDown={(event) => { if (event.key === 'Escape') setMenuOpen(false); }}>
              {NAV.filter(([href]) => (href !== '/affiliate' || affiliateEnabled)
                && (href !== '/wallet' || walletEnabled)).map(([href, label]) => {
                const active = href === '/' ? path === '/' : path === href || path.startsWith(href + '/');
                return <Link key={href} href={href} onClick={() => setMenuOpen(false)} className={active ? 'active' : undefined} aria-current={active ? 'page' : undefined}>{label}</Link>;
              })}
            </nav>
          </>
        )}
        {!loginPage && (
          <div className="row creator-header-actions">
            {authed ? (
              <>
                <button type="button" className="btn ghost sm vp-theme" onClick={toggleTheme} aria-label={dark ? 'حالت روشن' : 'حالت تیره'} title={dark ? 'حالت روشن' : 'حالت تیره'}>
                  {dark
                    ? <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" /></svg>
                    : <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z" /></svg>}
                </button>
                <a className="btn ghost sm" href={BRAND.shopUrl}>فروشگاه</a>
                <button type="button" className="btn ghost sm" onClick={() => { clearAuth(); setAuthed(false); location.assign('/login'); }}>خروج</button>
              </>
            ) : <Link className="btn sm" href="/login">ورود</Link>}
          </div>
        )}
      </div>
    </header>
  );
}
