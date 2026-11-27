'use client';
import { isSuperAdmin } from '@/lib/roles';
import { BRAND } from '@/lib/brand';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState, type ReactNode } from 'react';
import { loadAuth, saveAuth, revokeServerSession, TokenBundle } from '@/lib/api';
import NotificationBell from '@/components/NotificationBell';
import { FEATURES } from '@/lib/features';

const ALL_NAV: { href: string; label: string }[] = [
  { href: '/', label: 'داشبورد' },
  { href: '/products', label: 'کالاها' },
  { href: '/categories', label: 'دسته‌ها و زیر‌دسته‌ها' },
  { href: '/product-types', label: 'انواع کالا و فیلترها' },
  { href: '/orders', label: 'سفارش‌ها' },
  { href: '/hub', label: 'مرکز ارسال و مرجوعی' },
  { href: '/vendors', label: 'فروشندگان' },
  { href: '/vendor-requests', label: 'درخواست کالای فروشندگان' },
  { href: '/consultations', label: 'درخواست‌ها و سرنخ‌ها' },
  { href: '/tickets', label: 'تیکت‌ها' },
  { href: '/quotes', label: 'پیش‌فاکتورها' },
  { href: '/discount-codes', label: 'کدهای تخفیف' },
  { href: '/alerts', label: 'کم‌موجودی' },
  { href: '/stock-alerts', label: 'خبرم کن' },
  { href: '/reports', label: 'گزارش‌ها' },
  { href: '/projects', label: 'پروژه‌ها' },
  { href: '/reviews', label: 'نظرات' },
  { href: '/import', label: 'وارد کردن' },
  { href: '/builder-rules', label: 'قوانین سازنده' },
  { href: '/audit', label: 'لاگ تغییرات' },
  { href: '/commission', label: 'کمیسیون و قواعد فروش' },
  { href: '/payments', label: 'پرداخت‌ها' },
  { href: '/payments/reconciliation', label: 'تطبیق پرداخت‌ها' },
  { href: '/finance', label: 'دفتر مالی فروشندگان' },
  { href: '/finance/payouts', label: 'واریز به فروشندگان' },
  { href: '/finance/refunds', label: 'بازپرداخت به مشتری' },
  { href: '/gateways', label: 'درگاه‌ها' },
  { href: '/users', label: 'کاربران' },
  { href: '/site', label: 'محتوای سایت' },
  { href: '/blog', label: 'بلاگ و راهنماها' },
  { href: '/blog/authors', label: 'نویسندگان' },
  { href: '/notifications', label: 'اعلان‌ها' },
  { href: '/settings', label: 'تنظیمات' },
];

const NAV = ALL_NAV.filter((n) => (n.href !== '/projects' || FEATURES.projects) && (n.href !== '/builder-rules' || FEATURES.smartPlanner));

export default function AdminShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [auth, setAuth] = useState<TokenBundle | null>(null);
  const [drawer, setDrawer] = useState(false);
  const isLogin = pathname?.startsWith('/login');

  const [checked, setChecked] = useState(false);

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
        <button type="button" className="admin-menu-btn" aria-label="منو" onClick={() => setDrawer(true)}>☰</button>
        <Link className="brand" href="/" aria-label={`پنل ادمین ${BRAND.name}`}>
          <img src="/images/logo.png?v=2" alt="" width={32} height={32} />
          <span className="admin-brand-text">پنل ادمین {BRAND.name}</span>
        </Link>
        <div className="admin-top-actions">
          {auth ? (
            <>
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
          <nav className="admin-side-nav" onClick={() => setDrawer(false)}>
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} className={active(n.href) ? 'active' : undefined}>{n.label}</Link>
            ))}
          </nav>
        </aside>
        {drawer && <div className="admin-backdrop" onClick={() => setDrawer(false)} />}
        <main className="admin-main">{children}</main>
      </div>
    </div>
  );
}
