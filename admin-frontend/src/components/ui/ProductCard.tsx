import Link from 'next/link';
import { formatToman, t } from '@/lib/i18n';

export type ProductCardData = {
  id: number; name_fa: string; price_toman: number; stock: number; sku: string; image_path?: string | null;
};

export default function ProductCard({ p }: { p: ProductCardData }) {
  const img = p.image_path || '/images/placeholders/product-demo.png?v=2';
  return (
    <article className="card card-hover product-card micro stack fade-up">
      <Link href={`/product/${p.id}`} className="thumb" aria-label={p.name_fa}>
        <img src={img} alt={p.name_fa} loading="lazy" width={400} height={300} />
      </Link>
      <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>{p.sku}</div>
      <Link href={`/product/${p.id}`}><strong>{p.name_fa}</strong></Link>
      <div className="price">{formatToman(p.price_toman)} <span style={{ fontSize: 'var(--text-sm)', fontWeight: 500 }}>{t.shop.toman}</span></div>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span className={`badge ${p.stock > 0 ? 'ok' : 'danger'}`}>
          {p.stock > 0 ? `${t.shop.stock}: ${formatToman(p.stock)}` : 'ناموجود'}
        </span>
        <Link className="btn sm" href={`/product/${p.id}`}>{t.shop.view}</Link>
      </div>
    </article>
  );
}
