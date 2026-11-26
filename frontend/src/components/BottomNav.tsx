'use client';
import { FEATURES } from '@/lib/features';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { t } from '@/lib/i18n';

function IconHome() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-5v-6H10v6H5a1 1 0 0 1-1-1v-9.5z"/></svg>);
}
function IconShop() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M4 9h16l-1.2 10.2A2 2 0 0 1 16.81 21H7.19a2 2 0 0 1-1.99-1.8L4 9z"/><path d="M8 9V7a4 4 0 0 1 8 0v2"/></svg>);
}
function IconCart() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><circle cx="9" cy="20" r="1.2"/><circle cx="17" cy="20" r="1.2"/><path d="M3 4h2l2.4 11.2a1 1 0 0 0 1 .8h8.8a1 1 0 0 0 1-.8L20 8H7"/></svg>);
}
function IconUser() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><circle cx="12" cy="8" r="3.5"/><path d="M5 19.5c1.8-3.2 4.2-4.5 7-4.5s5.2 1.3 7 4.5"/></svg>);
}
function IconGrid() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/></svg>);
}

const items = [
  { href: '/', label: t.nav.home, Icon: IconHome, also: [] as string[] },
  FEATURES.projects
    ? { href: '/solutions', label: 'راهکارها', Icon: IconGrid, also: ['/category'] }
    : { href: '/become-vendor', label: 'همکاری', Icon: IconGrid, also: [] as string[] },
  { href: '/shop', label: t.nav.shop, Icon: IconShop },
  { href: '/cart', label: t.nav.cart, Icon: IconCart },
  { href: '/account', label: t.nav.account, Icon: IconUser },
];

export default function BottomNav() {
  const pathname = usePathname();
  return (
    <nav className="bottom-nav" aria-label="منوی موبایل">
      {items.map(({ href, label, Icon, also }) => {
        const active = href === '/'
          ? pathname === '/'
          : pathname.startsWith(href) || (also || []).some((a) => pathname.startsWith(a));
        return (
          <Link key={href} href={href} className={active ? 'active' : ''} aria-current={active ? 'page' : undefined}>
            <Icon />
            <span>{label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
