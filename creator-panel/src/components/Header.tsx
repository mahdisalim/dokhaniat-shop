'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { bk } from '@/lib/brand';
import { clearAuth, getAuth } from '@/lib/api';
import { creatorApi } from '@/lib/creator';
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
          ['/profile', 'تکمیل حساب'],
          ['/notifications', 'اعلان‌ها'],
        ].filter(([href]) => href !== '/affiliate' || affiliateEnabled).map(([href, name]) => (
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
