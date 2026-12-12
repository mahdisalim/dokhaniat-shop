'use client';
import { isSuperAdmin } from '@/lib/roles';
import { BRAND, bk } from '@/lib/brand';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState, type ReactNode } from 'react';
import { loadAuth, saveAuth, revokeServerSession, TokenBundle } from '@/lib/api';
import NotificationBell from '@/components/NotificationBell';
import { FEATURES } from '@/lib/features';

const NAV_GROUPS = [
  { label: 'داشبورد', links: [
    { href: '/', label: 'داشبورد' },
  ] },
  { label: 'سفارش و ارسال', links: [
    { href: '/orders', label: 'سفارش‌ها' },
    { href: '/hub', label: 'مرکز ارسال و مرجوعی' },
  ] },
  { label: 'کاتالوگ', links: [
    { href: '/products', label: 'کالاها' },
    { href: '/categories', label: 'دسته‌ها و زیر‌دسته‌ها' },
    { href: '/product-types', label: 'انواع کالا و فیلترها' },
    { href: '/vendor-requests', label: 'درخواست کالای فروشندگان' },
    { href: '/reviews', label: 'نظرات' },
    { href: '/import', label: 'وارد کردن' },
    { href: '/alerts', label: 'کم‌موجودی' },
    { href: '/stock-alerts', label: 'خبرم کن' },
    { href: '/builder-rules', label: 'قوانین سازنده', enabled: FEATURES.smartPlanner },
    { href: '/taste-builder', label: 'ست‌ساز و طعم‌شناسی', enabled: FEATURES.tasteBuilderAdmin },
  ] },
  { label: 'فروشندگان و مشتریان', links: [
    { href: '/vendors', label: 'فروشندگان' },
    ...(FEATURES.wholesale ? [{ href: '/wholesale-buyers', label: 'خریداران عمده' }] : []),
    { href: '/users', label: 'کاربران' },
    { href: '/tickets', label: 'تیکت‌ها' },
    { href: '/consultations', label: 'درخواست‌ها و سرنخ‌ها', enabled: FEATURES.consult },
  ] },
  { label: 'مالی', links: [
    ...(FEATURES.wallet && (FEATURES.walletVendor || FEATURES.walletCreator) ? [{ href: '/wallet', label: 'کیف پول و برداشت‌ها' }] : []),
    ...(FEATURES.wallet && FEATURES.walletGifts ? [{ href: '/wallet/gifts', label: 'کمپین‌های هدیهٔ کیف پول' }] : []),
    ...(FEATURES.wallet && FEATURES.walletOffers ? [{ href: '/wallet/offers', label: 'خدمات و پیشنهادهای پلتفرم' }] : []),
    { href: '/payments', label: 'پرداخت‌ها' },
    { href: '/payments/reconciliation', label: 'تطبیق پرداخت‌ها' },
    { href: '/finance', label: 'دفتر مالی فروشندگان' },
    { href: '/finance/payouts', label: 'واریز به فروشندگان' },
    { href: '/finance/refunds', label: 'بازپرداخت به مشتری' },
    { href: '/commission', label: 'کمیسیون و قواعد فروش' },
    { href: '/discount-codes', label: 'کدهای تخفیف' },
    { href: '/quotes', label: 'پیش‌فاکتورها' },
    { href: '/gateways', label: 'درگاه‌ها' },
  ] },
  { label: 'محتوا', links: [
    { href: '/site', label: 'محتوای سایت' },
    { href: '/creators', label: 'تولیدکنندگان', enabled: FEATURES.creators },
    { href: '/blog', label: 'بلاگ و راهنماها' },
    { href: '/blog/authors', label: 'نویسندگان' },
    { href: '/projects', label: 'پروژه‌ها', enabled: FEATURES.projects },
  ] },
  { label: 'سیستم', links: [
    { href: '/club', label: 'باشگاه مشتریان و اشتراک‌ها', enabled: FEATURES.club },
    { href: '/vendor-program', label: 'برنامهٔ فروشندگان' },
    { href: '/settings', label: 'تنظیمات' },
    { href: '/notifications', label: 'اعلان‌ها' },
    { href: '/reports', label: 'گزارش‌ها' },
    { href: '/audit', label: 'لاگ تغییرات' },
  ] },
];
const NAV = NAV_GROUPS.flatMap((group) => group.links).filter((link) => link.enabled !== false);

export default function AdminShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [auth, setAuth] = useState<TokenBundle | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [query, setQuery] = useState('');
  const [dark, setDark] = useState(false);
  const isLogin = pathname?.startsWith('/login');

  const [checked, setChecked] = useState(false);

  useEffect(() => {
    setDark(document.documentElement.getAttribute('data-theme') === 'dark');
  }, []);
  useEffect(() => {
    if (isLogin) { document.title = `ورود | ${BRAND.name}`; return; }
    const section = NAV.filter((link) => link.href === '/' ? pathname === '/' : pathname?.startsWith(link.href))
      .sort((a, b) => b.href.length - a.href.length)[0]?.label || 'پنل مدیریت';
    document.title = `${section} | ${BRAND.name}`;
  }, [pathname, isLogin]);

  function toggleTheme() {
    const next = dark ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem(bk('theme'), next); } catch { /* private mode */ }
    setDark(!dark);
  }

  // Guard every admin route: only an admin session may see anything but /login.
  useEffect(() => {
    const a = loadAuth();
    setAuth(a);
    if (isLogin) { setChecked(true); return; }
    if (!a || !isSuperAdmin(a.role)) {
      if (a) saveAuth(null); // a non-admin session never stays on the admin host
      setChecked(false);
      const here = (pathname || '/') + (typeof window !== 'undefined' ? window.location.search : '');
      router.replace(here && here !== '/' ? `/login?next=${encodeURIComponent(here)}` : '/login');
      return;
    }
    setChecked(true);
  }, [pathname, isLogin, router]);

  function logout() {
    revokeServerSession();
    saveAuth(null);
    setAuth(null);
    router.push('/login');
  }

  function active(href: string) {
    if (href === '/') return pathname === '/';
    if (!pathname?.startsWith(href)) return false;
    // most specific nav entry wins (/blog vs /blog/authors)
    return !NAV.some((n) => n.href !== href && n.href.startsWith(href) && pathname.startsWith(n.href));
  }

  if (isLogin) {
    return <>{children}</>;
  }
  if (!checked) {
    return <div className="admin-guard muted" role="status" style={{ padding: '3rem', textAlign: 'center' }}>در حال بررسی دسترسی…</div>;
  }

  return (
    <div className="admin-app">
      <header className="admin-topbar">
        <button type="button" className="admin-menu-btn" aria-label="منو" onClick={() => setDrawer(true)}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" /></svg>
        </button>
        <Link className="brand" href="/" aria-label={`پنل ادمین ${BRAND.name}`}>
          <img src={BRAND.logo} alt="" width={32} height={32} onError={(event) => { event.currentTarget.hidden = true; }} />
          <span className="admin-brand-text">پنل ادمین {BRAND.name}</span>
        </Link>
        <div className="admin-top-actions">
          {auth ? (
            <>
              <button type="button" className="btn ghost sm admin-theme-toggle" onClick={toggleTheme} aria-label={dark ? 'تغییر به حالت روشن' : 'تغییر به حالت تیره'} title={dark ? 'حالت روشن' : 'حالت تیره'}>
                {dark ? <span aria-hidden="true">☀</span> : <span aria-hidden="true">☾</span>}
              </button>
              <NotificationBell />
              <span className="admin-user">{auth.full_name || 'ادمین'}</span>
              <button type="button" className="btn sm secondary" onClick={logout}>خروج</button>
            </>
          ) : (
            <Link className="btn sm" href="/login">ورود</Link>
          )}
        </div>
      </header>

      <div className="admin-body">
        <aside className={`admin-sidebar ${drawer ? 'open' : ''}`}>
          <div className="admin-sidebar-head">
            <strong>منو</strong>
            <button type="button" className="btn ghost sm admin-drawer-close" aria-label="بستن منو" onClick={() => setDrawer(false)}>✕</button>
          </div>
          <nav className="admin-side-nav" aria-label="منوی مدیریت">
            <input className="input" type="search" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="جست‌وجو در منو" placeholder="جست‌وجو در منو" />
            {NAV_GROUPS.map((group) => {
              const term = query.trim();
              const links = group.links.filter((link) => link.enabled !== false && (group.label.includes(term) || link.label.includes(term)));
              if (!links.length) return null;
              return (
                <details key={group.label} open={Boolean(term) || links.some((link) => active(link.href))}>
                  <summary>{group.label}</summary>
                  {links.map((link) => (
                    <Link key={link.href} href={link.href} onClick={() => setDrawer(false)} aria-current={active(link.href) ? 'page' : undefined} className={active(link.href) ? 'active' : undefined}>{link.label}</Link>
                  ))}
                </details>
              );
            })}
          </nav>
        </aside>
        {drawer && <div className="admin-backdrop" onClick={() => setDrawer(false)} />}
        <main className="admin-main">{children}</main>
      </div>
    </div>
  );
}
