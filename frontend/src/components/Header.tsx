'use client';
import { BRAND, bk, bev } from '@/lib/brand';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { t } from '@/lib/i18n';
import { api, loadAuth } from '@/lib/api';
import { useAuth } from '@/lib/useAuth';
import { loginRequiredPath } from '@/lib/loginRequired';
import LiveSearch from '@/components/shop/LiveSearch';
import MegaMenu from '@/components/shop/MegaMenu';
import MobileMenu from '@/components/shop/MobileMenu';
import { FEATURES } from '@/lib/features';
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
  const auth = useAuth();
  // #18: nav/brand come from the server layout, so the header does not reflow after load.
  const [site, setSite] = useState<Site>(initialSite || { name: t.brand, logo: BRAND.logo, nav: [] });
  const [theme, setTheme] = useState<'light' | 'dark'>('light');
  const [moreOpen, setMoreOpen] = useState(false);
  const [compareCount, setCompareCount] = useState(0);
  const [cartCount, setCartCount] = useState(0);
  const [wishCount, setWishCount] = useState(0);
  const moreRef = useRef<HTMLDivElement>(null);
  // Mobile: the action row scrolls sideways; fade hints show when more buttons are off-screen.
  const actionsRef = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ start: false, end: false });
  useEffect(() => {
    const el = actionsRef.current;
    if (!el) return;
    const update = () => {
      const max = el.scrollWidth - el.clientWidth;
      const pos = Math.abs(el.scrollLeft); // RTL: 0 at the start, negative towards the end
      setEdges((p) => {
        const n = { start: max > 2 && pos > 2, end: max > 2 && pos < max - 2 };
        return p.start === n.start && p.end === n.end ? p : n;
      });
    };
    update();
    el.addEventListener('scroll', update, { passive: true });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(update) : null;
    ro?.observe(el);
    Array.from(el.children).forEach((c) => ro?.observe(c));
    window.addEventListener('resize', update);
    return () => { el.removeEventListener('scroll', update); ro?.disconnect(); window.removeEventListener('resize', update); };
  }, [auth?.access_token]);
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

        <div className={`header-actions-wrap ${edges.start ? 'more-start' : ''} ${edges.end ? 'more-end' : ''}`}>
        <div className="header-actions" ref={actionsRef}>
          <MobileMenu extra={[...primary, ...moreItems].filter((n, i, arr) => n.href !== '/' && arr.findIndex((x) => x.href === n.href) === i)} />
          <LiveSearch />
          <IconBtn label="تغییر تم" onClick={toggleTheme} className="theme-toggle">{theme === 'light' ? '🌙' : '☀️'}</IconBtn>
          <IconBtn label="علاقه‌مندی" href={auth ? "/wishlist" : loginRequiredPath("/wishlist", "wishlist")} count={wishCount} className="wishlist-link">♡</IconBtn>
          <IconBtn label="مقایسه" href="/compare" count={compareCount} className="compare-link">⇄</IconBtn>
          <IconBtn label={t.nav.cart} onClick={() => setOpen(true)} className="header-cart-btn" count={cartCount} attrs={{ 'data-cart-target': '1' }}>🛒</IconBtn>
          <HeaderAccount />
        </div>
        </div>
      </div>
    </header>
  );
}
