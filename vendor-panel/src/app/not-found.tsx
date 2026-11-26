import Link from 'next/link';

export default function NotFound() {
  return (
    <div className="card vp-empty" style={{ textAlign: 'center', margin: '2rem auto', maxWidth: 560 }}>
      <div aria-hidden="true" style={{ fontSize: 56, fontWeight: 800, color: 'var(--primary)' }}>۴۰۴</div>
      <h1 style={{ margin: 0, color: 'var(--text)' }}>صفحه پیدا نشد</h1>
      <p className="muted">این آدرس در پنل فروشنده وجود ندارد.</p>
      <div className="row" style={{ justifyContent: 'center' }}>
        <Link className="btn" href="/">بازگشت به داشبورد</Link>
        <Link className="btn secondary" href="/orders">سفارش‌ها</Link>
      </div>
    </div>
  );
}
