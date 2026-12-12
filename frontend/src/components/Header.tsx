'use client';
import { BRAND, bk, bev } from '@/lib/brand';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { t } from '@/lib/i18n';
import { api, loadAuth } from '@/lib/api';
import { useAuth } from '@/lib/useAuth';
import { loginRequiredPath } from '@/lib/loginRequired';
import LiveSearch from '@/components/shop/LiveSearch';
import MegaMenu from '@/components/shop/MegaMenu';
import MobileMenu from '@/components/shop/MobileMenu';
import { changeBuyMode, useBuyMode } from '@/lib/buyMode';
import { FEATURES } from '@/lib/features';
import HeaderIcon from '@/components/shop/HeaderIcon';
import HeaderAccount from '@/components/account/HeaderAccount';
import { useCartUI } from '@/context/CartUIContext';
import { storefrontName } from '@/lib/display';
import { applyTheme, currentTheme } from '@/lib/theme';

import { normalizeHeaderSite, type HeaderSite } from '@/lib/site';
export type { HeaderSite };
type Site = HeaderSite;

function toFaCount(n: number) {
  if (n > 9) return '۹+';
  return String(n).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}

function IconBtn({
  label, onClick, href, children, count, className = '', attrs = {},
}: {
  label: string; onClick?: () => void; href?: string; children: ReactNode; count?: number; className?: string;
  attrs?: Record<string, string>;
}) {
  const inner = (
    <>
      <span className="icon-btn-glyph" aria-hidden>{children}</span>
      {typeof count === 'number' && count > 0 && <span className="icon-badge">{toFaCount(count)}</span>}
    </>
  );
  if (href) {
    return <Link className={`icon-btn ${className}`} href={href} aria-label={label} {...attrs}>{inner}</Link>;
  }
  return (
    <button type="button" className={`icon-btn ${className}`} onClick={onClick} aria-label={label} {...attrs}>
      {inner}
    </button>
  );
}

export default function Header({ initialSite }: { initialSite?: Site | null }) {
  const pathname = usePathname();
  const router = useRouter();
  const buyMode = useBuyMode();
  const auth = useAuth();
  // #18: nav/brand come from the server layout, so the header does not reflow after load.
  const [site, setSite] = useState<Site>(initialSite || { name: t.brand, logo: BRAND.logo, nav: [] });
  const [theme, setTheme] = useState<'light' | 'dark'>('light');
  const [moreOpen, setMoreOpen] = useState(false);
  const [compareCount, setCompareCount] = useState(0);
  const [cartCount, setCartCount] = useState(0);
  const [wishCount, setWishCount] = useState(0);
  const moreRef = useRef<HTMLDivElement>(null);
  const { setOpen } = useCartUI();

  useEffect(() => {
    if (!initialSite) {
      api<{ site: Site }>('/catalog/site', { auth: false }).then((d) => {
        if (d?.site) setSite(normalizeHeaderSite(d.site));
      }).catch(() => {});
    }
    const saved = typeof window !== 'undefined' ? localStorage.getItem(bk('theme')) : null;
    if (saved === 'dark' || saved === 'light') {
      setTheme(saved);
      document.documentElement.setAttribute('data-theme', saved);
    }
    const onTheme = () => setTheme(currentTheme());
    window.addEventListener(bev('theme'), onTheme);
    return () => window.removeEventListener(bev('theme'), onTheme);
  }, []);

  useEffect(() => {
    function syncCompare() {
      try {
        const raw = localStorage.getItem(bk('compare')) || '[]';
        const arr = JSON.parse(raw);
        setCompareCount(Array.isArray(arr) ? arr.length : 0);
      } catch { setCompareCount(0); }
    }
    syncCompare();
    window.addEventListener('storage', syncCompare);
    window.addEventListener(bev('compare'), syncCompare as EventListener);
    return () => {
      window.removeEventListener('storage', syncCompare);
      window.removeEventListener(bev('compare'), syncCompare as EventListener);
    };
  }, [pathname]);

  useEffect(() => {
    const a = loadAuth();
    if (!a) { setCartCount(0); setWishCount(0); return; }
    let cancelled = false;
    (async () => {
      try {
        const cart = await api<{ items?: { qty?: number }[]; item_count?: number }>('/orders/cart');
        if (!cancelled) {
          const n = cart?.item_count
            ?? (cart?.items || []).reduce((s, it) => s + (it.qty || 1), 0);
          setCartCount(n || 0);
        }
      } catch { if (!cancelled) setCartCount(0); }
      try {
        const ws = await api<unknown[]>('/orders/wishlist');
        if (!cancelled) setWishCount(Array.isArray(ws) ? ws.length : 0);
      } catch { if (!cancelled) setWishCount(0); }
    })();
    function onCart() {
      api<{ items?: { qty?: number }[]; item_count?: number }>('/orders/cart')
        .then((cart) => {
          const n = cart?.item_count
            ?? (cart?.items || []).reduce((s, it) => s + (it.qty || 1), 0);
          setCartCount(n || 0);
        }).catch(() => {});
    }
    function onWish() {
      api<unknown[]>('/orders/wishlist').then((ws) => setWishCount(Array.isArray(ws) ? ws.length : 0)).catch(() => {});
    }
    window.addEventListener(bev('cart'), onCart as EventListener);
    window.addEventListener(bev('wishlist'), onWish as EventListener);
    return () => {
      cancelled = true;
      window.removeEventListener(bev('cart'), onCart as EventListener);
      window.removeEventListener(bev('wishlist'), onWish as EventListener);
    };
  }, [pathname, auth?.access_token]);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (!moreRef.current?.contains(e.target as Node)) setMoreOpen(false);
    }
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  const active = (href: string) => {
    if (href === '/') return pathname === '/' ? 'active' : '';
    const base = href.split('?')[0].split('#')[0];
    return pathname === base || pathname.startsWith(base + '/') ? 'active' : '';
  };

  function selectBuyMode(mode: 'retail' | 'wholesale') {
    changeBuyMode(mode);
    if (mode === 'wholesale' && pathname === '/') router.push('/shop');
    else if (pathname.startsWith('/category/') || pathname.startsWith('/vendors/')) router.refresh();
  }

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light';
    setTheme(next);
    applyTheme(next);
  }

  const allNav = site.nav.length ? site.nav : [
    { label: t.nav.home, href: '/' },
    { label: t.nav.shop, href: '/shop' },
    { label: t.nav.support, href: '/support' },
    { label: t.nav.account, href: '/account' },
  ];

  // Round 6: first 4 site links are primary (after the sections mega menu); the rest go under «بیشتر».
  const SECONDARY = new Set(['/support', '/account', '/login', '/compare']);
  const primary: { label: string; href: string }[] = [];
  const seen = new Set<string>();
  for (const n of allNav) {
    if (primary.length >= 4) break;
    if (!SECONDARY.has(n.href.split('#')[0]) && !seen.has(n.href)) {
      primary.push(n);
      seen.add(n.href);
    }
  }

  // Blog tab: always in the primary nav (desktop + mobile menu), even if the CMS nav does not list it.
  const BLOG = { label: 'راهنما و بلاگ', href: '/guides' };
  if (!seen.has(BLOG.href)) {
    primary.push(BLOG);
    seen.add(BLOG.href);
  }

  const moreItems = [
    ...allNav.filter((n) => !seen.has(n.href)),
    ...(FEATURES.projects ? [{ label: 'محصولات و راهکارها', href: '/solutions' }] : []),
    ...(FEATURES.smartPlanner && FEATURES.consult ? [{ label: 'درخواست مشاوره', href: '/consult' }] : []),
    { label: 'همکاری با ما', href: '/become-vendor' },
    { label: 'مقایسه', href: '/compare' },
    { label: t.nav.support, href: '/support' },
    { label: 'سوالات متداول', href: '/faq' },
    { label: auth ? (auth.full_name || t.nav.account) : t.nav.account, href: '/account' },
  ].filter((n, i, arr) => arr.findIndex((x) => x.href === n.href) === i);

  return (
    <header className="site-header">
      <div className="container inner header-bar">
        <Link className="brand" href="/" aria-label={site.name}>
          <img src={site.logo} alt={`لوگوی ${site.name}`} width={36} height={36} />
          <span className="brand-text">{site.name}</span>
        </Link>

        <nav className="nav-desktop" aria-label="منوی اصلی">
          <MegaMenu />
          {primary.map((n, i) => (
            <Link key={n.href} className={`nav-link ${i >= 2 ? 'nav-opt' : ''} ${active(n.href)}`} href={n.href}>{n.label}</Link>
          ))}
          <div className="nav-more" ref={moreRef}>
            <button
              type="button"
              className={`nav-link more-btn ${moreOpen ? 'active' : ''}`}
              aria-expanded={moreOpen}
              aria-haspopup="menu"
              onClick={() => setMoreOpen((v) => !v)}
            >
              بیشتر ▾
            </button>
            {moreOpen && (
              <div className="more-panel card" role="menu">
                {/* #17: below 1920px the last primary links move in here instead of crowding the brand */}
                {primary.slice(2).map((n) => (
                  <Link key={`opt-${n.href}`} role="menuitem" className={`more-opt ${active(n.href)}`} href={n.href} onClick={() => setMoreOpen(false)}>
                    {n.label}
                  </Link>
                ))}
                {moreItems.map((n) => (
                  <Link key={n.href} role="menuitem" className={active(n.href)} href={n.href} onClick={() => setMoreOpen(false)}>
                    {n.label}
                  </Link>
                ))}
              </div>
            )}
          </div>
        </nav>

        <div className="header-actions-wrap">
        <div className="header-actions">
          <MobileMenu extra={[...primary, ...moreItems].filter((n, i, arr) => n.href !== '/' && arr.findIndex((x) => x.href === n.href) === i)} />
          <LiveSearch />
          <IconBtn label="تغییر تم" onClick={toggleTheme} className="theme-toggle"><HeaderIcon name={theme === 'light' ? 'moon' : 'sun'} /></IconBtn>
          <IconBtn label="علاقه‌مندی" href={auth ? "/wishlist" : loginRequiredPath("/wishlist", "wishlist")} count={wishCount} className="wishlist-link"><HeaderIcon name="heart" /></IconBtn>
          <IconBtn label="مقایسه" href="/compare" count={compareCount} className="compare-link"><HeaderIcon name="compare" /></IconBtn>
          <IconBtn label={t.nav.cart} onClick={() => {
            if (buyMode === 'wholesale') router.push('/cart?channel=wholesale');
            else if (window.matchMedia('(max-width: 767px)').matches) router.push('/cart');
            else setOpen(true);
          }} className="header-cart-btn" count={cartCount} attrs={{ 'data-cart-target': '1' }}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
              <circle cx="9" cy="20" r="1.2" /><circle cx="17" cy="20" r="1.2" /><path d="M3 4h2l2.4 11.2a1 1 0 0 0 1 .8h8.8a1 1 0 0 0 1-.8L20 8H7" />
            </svg>
          </IconBtn>
          <HeaderAccount />
        </div>
        </div>
      </div>
      {FEATURES.wholesale && <div className="container wholesale-mode">
        <div className="row buy-mode-switch" role="group" aria-label="حالت خرید">
          <button type="button" className={`chip ${buyMode === 'retail' ? 'active' : ''}`}
            aria-pressed={buyMode === 'retail'} onClick={() => selectBuyMode('retail')}>خرده</button>
          <button type="button" className={`chip ${buyMode === 'wholesale' ? 'active' : ''}`}
            aria-pressed={buyMode === 'wholesale'} onClick={() => selectBuyMode('wholesale')}>عمده</button>
        </div>
        <small className="wholesale-hint">عمده: تعداد بیشتر، قیمت کمتر، با تأیید فروشنده.</small>
        {buyMode === 'wholesale' && <span className="badge trust" role="status">حالت خرید عمده</span>}
      </div>}
    </header>
  );
}
