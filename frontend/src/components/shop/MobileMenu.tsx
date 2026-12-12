'use client';
import { FEATURES } from '@/lib/features';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { useAuth } from '@/lib/useAuth';
import { loginRequiredPath } from '@/lib/loginRequired';
import { storefrontName } from '@/lib/display';
import SectionIcon from '@/components/sections/SectionIcon';
import { BUILDER_HREF } from '@/lib/sections';
import AccountLogoutButton from '@/components/account/AccountLogoutButton';
import { initials } from '@/lib/account';
import { t } from '@/lib/i18n';
import { bev } from '@/lib/brand';
import Portal from '@/components/ui/Portal';
import { applyTheme, currentTheme, type Theme } from '@/lib/theme';
import { tasteNavLinks, type TastePlacements } from '@/lib/tastePlacements';

type Sub = { id: number; slug: string; name_fa: string; icon?: string; is_default?: boolean };
type Cat = { id: number; slug: string; name_fa: string; icon?: string | null; subcategories: Sub[] };

const QUICK = [
  { label: 'علاقه‌مندی‌ها', href: '/wishlist' },
  { label: 'مقایسه', href: '/compare' },
  { label: 'پشتیبانی', href: '/support' },
  { label: 'سوالات متداول', href: '/faq' },
];

/** Mobile (<900px) navigation drawer: sections with subsections + key links. */
export default function MobileMenu({ extra }: { extra: { label: string; href: string }[] }) {
  const [open, setOpen] = useState(false);
  const [cats, setCats] = useState<Cat[] | null>(null);
  const [placements, setPlacements] = useState<TastePlacements>();
  const [expanded, setExpanded] = useState<string | null>(null);
  const auth = useAuth();
  const pathname = usePathname();
  const btnRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [theme, setTheme] = useState<Theme>('light');

  useEffect(() => {
    setTheme(currentTheme());
    const onTheme = () => setTheme(currentTheme());
    window.addEventListener(bev('theme'), onTheme);
    return () => window.removeEventListener(bev('theme'), onTheme);
  }, []);
  const close = () => { setOpen(false); btnRef.current?.focus(); };

  useEffect(() => { setOpen(false); }, [pathname]);
  useEffect(() => {
    if (open && !cats) {
      Promise.all([
        api<Cat[]>('/catalog/mega-menu', { auth: false }),
        api<{ site?: { taste_placements?: TastePlacements } }>('/catalog/site', { auth: false }).catch(() => null),
      ]).then(([r, site]) => { setCats(r || []); setPlacements(site?.site?.taste_placements); }).catch(() => setCats([]));
    }
  }, [open, cats]);
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    setTimeout(() => panelRef.current?.querySelector<HTMLElement>('a,button')?.focus(), 30);
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') { setOpen(false); btnRef.current?.focus(); }
      if (e.key === 'Tab' && panelRef.current) {
        const f = panelRef.current.querySelectorAll<HTMLElement>('a,button');
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    }
    document.addEventListener('keydown', onKey);
    return () => { document.body.style.overflow = prev; document.removeEventListener('keydown', onKey); };
  }, [open]);

  return (
    <>
      <button
        ref={btnRef}
        type="button"
        className="icon-btn show-mobile-only mobile-menu-btn"
        aria-label="منوی سایت"
        aria-expanded={open}
        aria-controls="mobile-menu"
        onClick={() => setOpen(true)}
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M4 6h16M4 12h16M4 18h16" /></svg>
      </button>
      {open && (
        <Portal>
          <div className="mm-backdrop" onClick={close} aria-hidden />
          <div id="mobile-menu" ref={panelRef} className="mm-panel" role="dialog" aria-modal="true" aria-label="منوی سایت">
            <div className="mm-head">
              <strong>منو</strong>
              <button type="button" className="mm-close" onClick={close} aria-label="بستن منو">
                <span aria-hidden>✕</span>
              </button>
            </div>
            <div className="mm-account">
              {auth ? (
                <Link href="/account" className="mm-account-link" onClick={() => setOpen(false)}>
                  <span className="header-avatar" aria-hidden>{initials(auth.full_name)}</span>
                  <span className="mm-account-meta">
                    <strong title={auth.full_name || undefined}>{auth.full_name || t.nav.account}</strong>
                    <span className="muted">حساب من</span>
                  </span>
                </Link>
              ) : (
                <Link href="/login" className="btn sm mm-login" onClick={() => setOpen(false)}>ورود / ثبت‌نام</Link>
              )}
            </div>
            {FEATURES.smartPlanner && (
              <Link href={BUILDER_HREF} className="mm-builder">
                <SectionIcon name="home" size={22} />
                <span className="mm-builder-text"><strong>خانهٔ هوشمند من</strong><span>طراحی پکیج در چند دقیقه</span></span>
              </Link>
            )}
            <div className="mm-title">دسته‌بندی کالاها</div>
            {!cats && <div className="skeleton" style={{ height: 180 }} />}
            <ul className="mm-sections">
              {(cats || []).map((c) => {
                const subs = c.subcategories.filter((s) => !s.is_default);
                const tasteLinks = tasteNavLinks(c.slug, placements, FEATURES.tasteTest, FEATURES.hookahBuilder);
                const hasChildren = subs.length > 0 || tasteLinks.length > 0;
                const isOpen = expanded === c.slug;
                return (
                  <li key={c.slug}>
                    <div className="mm-sec-row">
                      <Link href={`/category/${c.slug}`} className="mm-sec-link">
                        <SectionIcon name={c.icon} size={20} />
                        {storefrontName(c.name_fa)}
                      </Link>
                      {hasChildren && (
                        <button
                          type="button"
                          className="mm-expand"
                          aria-expanded={isOpen}
                          aria-controls={`mm-sub-${c.slug}`}
                          aria-label={`زیربخش‌های ${storefrontName(c.name_fa)}`}
                          onClick={() => setExpanded(isOpen ? null : c.slug)}
                        >
                          <span aria-hidden>{isOpen ? '−' : '+'}</span>
                        </button>
                      )}
                    </div>
                    {hasChildren && isOpen && (
                      <ul id={`mm-sub-${c.slug}`} className="mm-subs">
                        {subs.map((s) => (
                          <li key={s.slug}><Link href={`/category/${c.slug}/${s.slug}`}>{storefrontName(s.name_fa)}</Link></li>
                        ))}
                        {tasteLinks.map((item) => <li key={item.href}><Link href={item.href}>{item.label}</Link></li>)}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
            <div className="mm-title">دسترسی سریع</div>
            <ul className="mm-links">
              {[...extra, ...QUICK.filter((q) => !extra.some((e) => e.href === q.href))]
                .filter((n) => !['/account', '/login'].includes(n.href.split('?')[0]))
                .map((n) => {
                let href = n.href;
                if (!auth && (href === '/wishlist' || href.startsWith('/wishlist'))) href = loginRequiredPath('/wishlist', 'wishlist');
                return (
                  <li key={n.href}><Link href={href} aria-current={pathname === n.href ? 'page' : undefined}>{n.label}</Link></li>
                );
              })}
            </ul>
            <button
              type="button"
              className="mm-theme"
              role="switch"
              aria-checked={theme === 'dark'}
              onClick={() => applyTheme(theme === 'dark' ? 'light' : 'dark')}
            >
              <span>حالت تیره</span>
              <span className="mm-switch" aria-hidden><span /></span>
            </button>
            {auth && (
              <div className="mm-logout-wrap">
                <AccountLogoutButton onDone={() => setOpen(false)} />
              </div>
            )}
          </div>
        </Portal>
      )}
    </>
  );
}
