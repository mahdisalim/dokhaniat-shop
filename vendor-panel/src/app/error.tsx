'use client';
import Link from 'next/link';

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="card vp-empty" role="alert" style={{ textAlign: 'center', margin: '2rem auto', maxWidth: 560 }}>
      <h1 style={{ margin: 0, color: 'var(--text)' }}>مشکلی پیش آمد</h1>
      <p className="muted">بارگذاری این بخش انجام نشد. اتصال را بررسی و دوباره تلاش کنید.</p>
      <div className="row" style={{ justifyContent: 'center' }}>
        <button type="button" className="btn" onClick={reset}>تلاش دوباره</button>
        <Link className="btn secondary" href="/">داشبورد</Link>
      </div>
    </div>
  );
}
