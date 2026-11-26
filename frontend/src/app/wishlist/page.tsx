'use client';
import { useRequireAuth } from '@/lib/useAuth';
import WishlistPanel from '@/components/account/WishlistPanel';

export default function WishlistPage() {
  const ready = useRequireAuth('/wishlist', 'wishlist');
  if (!ready) return <div className="card skeleton" style={{ height: 220 }} aria-busy="true" />;
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>علاقه‌مندی‌ها</h1>
      <WishlistPanel />
    </div>
  );
}
