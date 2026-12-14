'use client';
import { bev } from '@/lib/brand';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { t } from '@/lib/i18n';
import { useBuyMode } from '@/lib/buyMode';

function IconHome() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-5v-6H10v6H5a1 1 0 0 1-1-1v-9.5z"/></svg>);
}
function IconSearch() {
  return (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><circle cx="10.5" cy="10.5" r="5.5"/><path d="m14.5 14.5 5 5"/></svg>);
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
  { href: '/', label: t.nav.home, Icon: IconHome },
  { href: '/#mk-cats', label: 'دسته‌بندی', Icon: IconGrid },
  { href: null, label: 'جست‌وجو', Icon: IconSearch },
  { href: '/cart', label: t.nav.cart, Icon: IconCart },
  { href: '/account', label: t.nav.account, Icon: IconUser },
];

export default function BottomNav() {
  const pathname = usePathname();
  const buyMode = useBuyMode();
  return (
    <nav className="bottom-nav" aria-label="منوی موبایل">
      {items.map(({ href, label, Icon }) => {
        if (!href) return (
          <button key={label} type="button" onClick={() => window.dispatchEvent(new Event(bev('search')))}>
            <Icon />
            <span>{label}</span>
          </button>
        );
        const active = href === '/'
          ? pathname === '/'
          : pathname.startsWith(href);
        return (
          <Link key={href} href={href === '/cart' && buyMode === 'wholesale' ? '/cart?channel=wholesale' : href} className={active ? 'active' : ''} aria-current={active ? 'page' : undefined}>
            <Icon />
            <span>{label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
