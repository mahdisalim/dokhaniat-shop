'use client';
import { FEATURES } from '@/lib/features';
import { bk } from '@/lib/brand';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { t } from '@/lib/i18n';
import { api, loadAuth, saveAuth, revokeServerSession, TokenBundle } from '@/lib/api';
import LiveSearch from '@/components/shop/LiveSearch';
import MegaMenu from '@/components/shop/MegaMenu';
import { useCartUI } from '@/context/CartUIContext';

type Site = { name: string; logo: string; nav: { label: string; href: string }[] };

export default function Header() {
  const pathname = usePathname();
  const router = useRouter();
  const [auth, setAuth] = useState<TokenBundle | null>(null);
  const [site, setSite] = useState<Site>({ name: t.brand, logo: '/images/logo.png?v=2', nav: [] });
  const [theme, setTheme] = useState<'light' | 'dark'>('light');
  const { setOpen } = useCartUI();

  useEffect(() => { setAuth(loadAuth()); }, [pathname]);
  useEffect(() => {
    api<{ site: Site }>('/catalog/site', { auth: false }).then((d) => {
      if (d?.site) setSite({ name: d.site.name || t.brand, logo: d.site.logo || '/images/logo.png?v=2', nav: d.site.nav || [] });
    }).catch(() => {});
    const saved = typeof window !== 'undefined' ? localStorage.getItem(bk('theme')) : null;
    if (saved === 'dark' || saved === 'light') {
      setTheme(saved);
      document.documentElement.setAttribute('data-theme', saved);
    }
  }, []);

  const active = (href: string) => {
    if (href === '/') return pathname === '/' ? 'active' : '';
    return pathname === href || pathname.startsWith(href + '/') ? 'active' : '';
  };

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light';
    setTheme(next);
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem(bk('theme'), next);
  }

  const nav = site.nav.length ? site.nav : [
    { label: t.nav.home, href: '/' },
    { label: t.nav.shop, href: '/shop' },
    { label: t.nav.support, href: '/support' },
    { label: t.nav.account, href: '/account' },
  ];

  return (
    <header className="site-header">
      <div className="container inner">
        <Link className="brand" href="/" aria-label={site.name}>
          <img src={site.logo} alt="" width={36} height={36} />
          <span>{site.name}</span>
        </Link>
        <nav className="nav-desktop" aria-label="منوی اصلی">
          <MegaMenu />
          {nav.map((n) => (
            <Link key={n.href} className={active(n.href)} href={n.href}>{n.label}</Link>
          ))}
          {FEATURES.smartPlanner && <Link className={active('/builder')} href="/builder">خانه‌ی هوشمند من</Link>}
          <Link className={active('/compare')} href="/compare">مقایسه</Link>
        </nav>
        <div className="row header-actions">
          <LiveSearch />
          <button type="button" className="btn ghost sm" onClick={toggleTheme} aria-label="تغییر تم">
            {theme === 'light' ? '🌙' : '☀️'}
          </button>
          <Link className="btn ghost sm" href="/wishlist" aria-label="علاقه‌مندی">♡</Link>
          <button type="button" className="btn secondary sm header-cart-btn" data-cart-target onClick={() => setOpen(true)} style={{ color: 'white', borderColor: 'rgba(255,255,255,.2)', background: 'transparent' }}>
            {t.nav.cart}
          </button>
          {auth ? (
            <button
              type="button"
              className="btn secondary sm"
              style={{ color: 'white', borderColor: 'rgba(255,255,255,.2)', background: 'transparent' }}
              onClick={() => { revokeServerSession(); saveAuth(null); setAuth(null); router.push('/'); }}
            >
              {t.nav.logout}
            </button>
          ) : (
            <Link className="btn sm" href="/login">{t.nav.login}</Link>
          )}
        </div>
      </div>
    </header>
  );
}
