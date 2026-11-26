'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { listRecentViews } from '@/lib/account';
import ProductCard, { ProductCardData } from '@/components/ui/ProductCard';

export default function RecentPage() {
  const [items, setItems] = useState<ProductCardData[] | null>(null);
  useEffect(() => {
    const ids = listRecentViews().map((x) => x.id);
    if (!ids.length) { setItems([]); return; }
    (async () => {
      const out: ProductCardData[] = [];
      for (const id of ids) {
        try {
          const p = await api<ProductCardData>(`/catalog/products/${id}`, { auth: false });
          out.push(p);
        } catch { /* removed or inactive */ }
      }
      setItems(out);
    })();
  }, []);

  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>بازدیدهای اخیر</h1>
      <p className="muted" style={{ margin: 0 }}>این فهرست روی همین دستگاه ذخیره می‌شود و به حساب شما در سرور وابسته نیست.</p>
      {!items && <div className="card skeleton" style={{ height: 180 }} />}
      {items && !items.length && <p className="muted">هنوز محصولی بازدید نشده است.</p>}
      {items && items.length > 0 && (
        <div className="grid grid-3">
          {items.map((p) => <ProductCard key={p.id} p={p} />)}
        </div>
      )}
    </div>
  );
}
