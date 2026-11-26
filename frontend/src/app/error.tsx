'use client';
import Link from 'next/link';
import EmptyArt from '@/components/ui/EmptyArt';

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="empty-state card fade-up" role="alert" style={{ margin: '2rem auto', maxWidth: 640 }}>
      <EmptyArt kind="orders" />
      <div className="stack" style={{ gap: '0.35rem' }}>
        <h1 style={{ margin: 0, fontSize: '1.4rem' }}>مشکلی پیش آمد</h1>
        <p className="muted" style={{ margin: 0 }}>بارگذاری این بخش انجام نشد. چند لحظه بعد دوباره تلاش کنید.</p>
      </div>
      <div className="row" style={{ justifyContent: 'center' }}>
        <button type="button" className="btn" onClick={reset}>تلاش دوباره</button>
        <Link className="btn secondary" href="/">خانه</Link>
      </div>
    </div>
  );
}
