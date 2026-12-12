'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { BRAND, bk } from '@/lib/brand';
import { clearAuth, getAuth } from '@/lib/api';
import { creatorApi } from '@/lib/creator';

const walletEnabled = process.env.NEXT_PUBLIC_FEATURE_WALLET === 'true'
  && process.env.NEXT_PUBLIC_FEATURE_WALLET_CREATOR === 'true';

export default function Header() {
  const path = usePathname();
  const [affiliateEnabled, setAffiliateEnabled] = useState(false);
  useEffect(() => {
    if (!getAuth()) { setAffiliateEnabled(false); return; }
    let live = true;
    creatorApi('/me/affiliate')
      .then(() => { if (live) setAffiliateEnabled(true); })
      .catch(() => { if (live) setAffiliateEnabled(false); });
    return () => { live = false; };
  }, [path]);
  return (
    <header className="container">
      <Link href="/" className="row" style={{ alignItems: 'center', gap: 8 }}>
        <img src={BRAND.logo} alt="" width={32} height={32} onError={(event) => { event.currentTarget.hidden = true; }} />
        <strong>{BRAND.name}</strong>
      </Link>
      <nav
        className="row"
        aria-label="پنل تولیدکننده"
        style={{ flexWrap: 'wrap' }}
      >
        {[
          ['/', 'خانه'],
          ['/videos', 'ویدیوها'],
          ['/articles', 'مقاله‌ها'],
          ['/affiliate', 'همکاری در فروش'],
          ['/wallet', 'کیف پول'],
          ['/profile', 'تکمیل حساب'],
          ['/notifications', 'اعلان‌ها'],
        ].filter(([href]) => (href !== '/affiliate' || affiliateEnabled)
          && (href !== '/wallet' || walletEnabled)).map(([href, name]) => (
          <Link className="btn ghost" key={href} href={href}>
            {name}
          </Link>
        ))}
        <button
          className="btn ghost"
          onClick={() => {
            const t =
              document.documentElement.dataset.theme === 'dark'
                ? 'light'
                : 'dark';
            document.documentElement.dataset.theme = t;
            localStorage.setItem(bk('theme'), t);
          }}
        >
          تغییر تم
        </button>
        <button
          className="btn ghost"
          onClick={() => {
            clearAuth();
            location.assign('/login');
          }}
        >
          خروج
        </button>
      </nav>
    </header>
  );
}
