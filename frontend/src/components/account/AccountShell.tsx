'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { api, validateSession, Me } from '@/lib/api';
import { loginRequiredPath } from '@/lib/loginRequired';
import { FEATURES } from '@/lib/features';
import { initials } from '@/lib/account';
import AccountLogoutButton from '@/components/account/AccountLogoutButton';
import { getGuestToken, guestHeaders } from '@/lib/guest';
import { TASTE_RESULTS_CHANGED_EVENT } from '@/lib/taste';

const ITEMS = [
  { href: '/account', label: 'پیشخوان', exact: true },
  { href: '/account/orders', label: 'سفارش‌ها', exact: false },
  { href: '/account/wishlist', label: 'علاقه‌مندی‌ها', exact: false },
  { href: '/account/addresses', label: 'آدرس‌ها', exact: false },
  { href: '/account/club', label: 'باشگاه من', exact: false },
  ...(FEATURES.tasteTest ? [{ href: '/account/taste', label: 'سلیقهٔ من', exact: false }] : []),
  { href: '/account/wallet', label: 'کیف پول', exact: false },
  { href: '/account/profile', label: 'تنظیمات حساب', exact: false },
  ...(FEATURES.wholesale ? [{ href: '/account/wholesale', label: 'خرید عمدهٔ من', exact: false }] : []),
  { href: '/account/consultations', label: 'درخواست‌ها', exact: false },
  { href: '/account/quotes', label: 'پیش‌فاکتورها', exact: false },
  { href: '/account/reviews', label: 'نظرها', exact: false },
  { href: '/account/recent', label: 'بازدیدهای اخیر', exact: false },
  { href: '/account/notifications', label: 'اعلان‌ها', exact: false },
  { href: '/account/support', label: 'پشتیبانی', exact: false },
];

export default function AccountShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [clubEnabled, setClubEnabled] = useState(false);
  const [walletEnabled, setWalletEnabled] = useState(false);
  const tasteClaimedRef = useRef(false);

  useEffect(() => {
    if (!FEATURES.club) return;
    let cancelled = false;
    api<{ enabled?: boolean }>('/club/plans', { auth: false })
      .then((result) => { if (!cancelled) setClubEnabled(result.enabled === true); })
      .catch(() => { if (!cancelled) setClubEnabled(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!FEATURES.wallet) return;
    let cancelled = false;
    api<{ wallet_enabled?: boolean }>('/wallet/me/finance')
      .then((result) => { if (!cancelled) setWalletEnabled(result.wallet_enabled === true); })
      .catch(() => { if (!cancelled) setWalletEnabled(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    const next = (pathname || '/account') + window.location.search;
    const reason = next.startsWith('/account/notifications') ? 'notifications'
      : next.startsWith('/account/orders') ? 'order-tracking'
      : next.startsWith('/account/quotes') ? 'quote'
      : 'account';
    let cancelled = false;
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) { router.replace(loginRequiredPath(next, reason)); return; }
      try {
        const me = await api<Me>('/auth/me');
        if (FEATURES.tasteTest && !tasteClaimedRef.current) {
          let hasGuestTasteToken = false;
          try { hasGuestTasteToken = Boolean(getGuestToken()); } catch { /* private browsing can block local storage */ }
          if (hasGuestTasteToken) {
            tasteClaimedRef.current = true;
            try {
              await api('/catalog/taste/results/claim', { method: 'POST', headers: guestHeaders(), body: '{}' });
              window.dispatchEvent(new Event(TASTE_RESULTS_CHANGED_EVENT));
            } catch {
              tasteClaimedRef.current = false;
            }
          }
        }
        if (!cancelled) setMe(me);
      } catch {
        if (!cancelled) router.replace(loginRequiredPath(next, reason));
      }
    })();
    return () => { cancelled = true; };
  }, [router, pathname, FEATURES.tasteTest]);

  if (!me) return <div className="card skeleton account-shell-loading" style={{ height: 220 }} />;

  const isActive = (it: typeof ITEMS[number]) =>
    it.exact ? pathname === it.href : pathname.startsWith(it.href);
  const visibleItems = ITEMS.filter((it) =>
    (it.href !== '/account/club' || clubEnabled) &&
    (it.href !== '/account/wallet' || (FEATURES.wallet && walletEnabled))
  );

  return (
    <div className="account-layout">
      <aside className="account-sidebar" aria-label="حساب کاربری">
        <div className="account-sidebar-user">
          <span className="header-avatar" aria-hidden>{initials(me.full_name)}</span>
          <div className="account-sidebar-user-meta">
            <strong title={me.full_name || undefined}>{me.full_name || 'حساب من'}</strong>
            {(me.email || me.phone) ? (
              <div className="account-sidebar-email muted" title={me.email || me.phone || undefined}>
                <span dir="ltr">{me.email || me.phone}</span>
              </div>
            ) : null}
          </div>
        </div>
        <nav className="account-sidebar-nav">
          {visibleItems.map((it) => (
            <Link key={it.href} href={it.href} className={isActive(it) ? 'is-active' : ''} aria-current={isActive(it) ? 'page' : undefined}>
              {it.label}
            </Link>
          ))}
        </nav>
        <div className="account-sidebar-foot">
          <AccountLogoutButton />
        </div>
      </aside>
      <div className="account-content">
        <details className="account-mobile-nav">
          <summary>بخش‌های حساب</summary>
          <nav className="account-sidebar-nav" aria-label="بخش‌های حساب">
          {visibleItems.map((it) => (
            <Link key={it.href} href={it.href} className={`chip ${isActive(it) ? 'active' : ''}`}>
              {it.label}
            </Link>
          ))}
          </nav>
        </details>
        <div className="account-main">{children}</div>
        <div className="account-mobile-logout">
          <AccountLogoutButton />
        </div>
      </div>
    </div>
  );
}
