'use client';
import SmartMirrorWidget from '@/components/shop/SmartMirrorWidget';
import Link from 'next/link';

export default function SmartMirrorDemoPage() {
  return (
    <div className="stack fade-up" style={{ maxWidth: 560, margin: '0 auto' }}>
      <Link href="/shop" className="muted">← فروشگاه</Link>
      <h1 style={{ margin: 0 }}>دموی آینه هوشمند</h1>
      <p className="muted">ساعت، آب‌وهوا، تقویم و سناریو نور — تعاملی و بدون سخت‌افزار</p>
      <SmartMirrorWidget />
    </div>
  );
}
