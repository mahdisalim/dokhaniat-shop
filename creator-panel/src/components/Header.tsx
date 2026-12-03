'use client';
import Link from 'next/link';
import { bk } from '@/lib/brand';
import { clearAuth } from '@/lib/api';
export default function Header() {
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
          ['/profile', 'تکمیل حساب'],
          ['/notifications', 'اعلان‌ها'],
        ].map(([href, name]) => (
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
