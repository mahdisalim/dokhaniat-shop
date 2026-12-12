'use client';
import Link from 'next/link';
import TicketsPanel from '@/components/support/TicketsPanel';

export default function AccountSupportPage() {
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>پشتیبانی</h1>
      <p className="muted" style={{ margin: 0 }}>
        تیکت‌های خود را از اینجا ثبت و پیگیری کنید. برای پرسش‌های رایج به{' '}
        <Link className="touch-target-link" href="/faq">سوالات متداول</Link> یا <Link className="touch-target-link" href="/support">صفحه پشتیبانی</Link> سر بزنید.
      </p>
      <TicketsPanel />
    </div>
  );
}
