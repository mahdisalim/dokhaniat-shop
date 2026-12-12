'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { BRAND, bk } from '@/lib/brand';
import { clearAuth, getAuth, vapi, type Profile } from '@/lib/api';
import { UNREAD_EVENT, type Inbox } from '@/lib/notify';

const NAV = [
  ['/', 'خانه'],
  ['/orders', 'سفارش‌ها'],
  ['/offers', 'کالاهای من'],
  ['/finance', 'مالی'],
  ['/club', 'باشگاه فروشندگان'],
  ['/affiliate', 'همکاری در فروش'],
  ['/onboarding', 'فروشگاه من'],
] as const;
const STATUS_NAV = [['/onboarding', 'وضعیت فروشگاه']] as const;

export default function Header() {
  const path = usePathname();
  const router = useRouter();
  const [authed, setAuthed] = useState(false);
  const [dark, setDark] = useState(false);
  const [unread, setUnread] = useState(0);
  const [approved, setApproved] = useState(false);
  const [clubEnabled, setClubEnabled] = useState(false);
  const [affiliateEnabled, setAffiliateEnabled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => { setAuthed(!!getAuth()); }, [path]);
  useEffect(() => {
    const section = [...NAV].sort((a, b) => b[0].length - a[0].length).find(([href]) => href === '/' ? path === '/' : path.startsWith(href))?.[1] || 'پنل فروشندگان';
    document.title = `${section} | ${BRAND.name}`;
  }, [path]);
  useEffect(() => {
    if (!authed) return;
    let live = true;
    vapi<Profile>('/me')
      .then((profile) => { if (live) setApproved(profile.status === 'approved'); })
      .catch(() => { if (live) setApproved(false); });
    vapi<{ enabled: boolean; affiliate_enabled?: boolean }>('/club/status')
      .then((status) => {
        if (live) {
          setClubEnabled(status.enabled);
          setAffiliateEnabled(status.affiliate_enabled === true);
        }
      })
      .catch(() => { if (live) { setClubEnabled(false); setAffiliateEnabled(false); } });
    const load = () => vapi<Inbox>('/me/notifications?limit=1').then((r) => { if (live) setUnread(r.unread); }).catch(() => { /* no profile yet */ });
    load();
    window.addEventListener(UNREAD_EVENT, load);
    return () => { live = false; window.removeEventListener(UNREAD_EVENT, load); };
  }, [authed, path]);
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
        <Link href="/" className="vp-brand"><img src={BRAND.logo} alt="" width={32} height={32} onError={(event) => { event.currentTarget.hidden = true; }} /><span className="vp-brand-copy">{BRAND.name}<small>پنل فروشندگان</small></span></Link>
        {authed && (
          <>
          <button type="button" className="btn ghost sm vp-menu-toggle" aria-expanded={menuOpen} aria-controls="vendor-nav" onClick={() => setMenuOpen(!menuOpen)}>منو</button>
          <nav id="vendor-nav" className={`vp-nav ${menuOpen ? 'is-open' : ''}`} aria-label="منوی پنل" onKeyDown={(e) => { if (e.key === 'Escape') setMenuOpen(false); }}>
            {(approved ? NAV.filter(([href]) => (href !== '/club' || clubEnabled)
              && (href !== '/affiliate' || affiliateEnabled)) : STATUS_NAV).map(([href, label]) => (
              <Link key={href} href={href} onClick={() => setMenuOpen(false)} aria-current={(href === '/' ? path === '/' : path.startsWith(href)) ? 'page' : undefined} className={(href === '/' ? path === '/' : path.startsWith(href)) ? 'active' : ''}>{label}</Link>
            ))}
          </nav>
          </>
        )}
        <div className="row vp-header-actions" style={{ marginInlineStart: 'auto' }}>
            <button type="button" className="btn ghost sm vp-theme" onClick={toggleTheme} aria-label={dark ? 'تغییر به حالت روشن' : 'تغییر به حالت تیره'} title={dark ? 'تغییر به حالت روشن' : 'تغییر به حالت تیره'}>
            {dark
              ? <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" /></svg>
              : <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z" /></svg>}
          </button>
          {authed && approved && (
            <Link href="/notifications" className="btn ghost sm vp-bell" aria-label={unread ? `اعلان‌ها، ${unread.toLocaleString('fa-IR')} خوانده‌نشده` : 'اعلان‌ها'}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" /></svg>
              {unread > 0 && <span className="vp-bell-badge" aria-hidden="true">{unread > 9 ? '۹+' : unread.toLocaleString('fa-IR')}</span>}
            </Link>
          )}
          <a className="btn ghost sm" href={BRAND.shopUrl}>فروشگاه</a>
          {authed ? (
            <button type="button" className="btn ghost sm" aria-label="خروج از حساب فروشنده" onClick={() => { clearAuth(); setAuthed(false); setApproved(false); router.push('/login'); }}>خروج</button>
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
