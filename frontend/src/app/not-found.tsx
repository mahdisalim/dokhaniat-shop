import Link from 'next/link';

export default function NotFound() {
  return (
    <div className="stack fade-up" style={{ textAlign: 'center', padding: '4rem 1rem' }}>
      <div style={{ fontSize: 72, fontWeight: 800, color: 'var(--brand)' }}>۴۰۴</div>
      <h1 style={{ margin: 0 }}>این صفحه پیدا نشد</h1>
      <p className="muted">شاید محصول جابه‌جا شده یا لینک منقضی است.</p>
      <div className="row" style={{ justifyContent: 'center', gap: 12 }}>
        <Link className="btn" href="/">خانه</Link>
        <Link className="btn secondary" href="/shop">فروشگاه</Link>
      </div>
    </div>
  );
}
