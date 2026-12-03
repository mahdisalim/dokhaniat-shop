import Link from 'next/link';
import { formatToman, t } from '@/lib/i18n';
import { storefrontName, parseCompareAt, discountPercent } from '@/lib/display';
import { stockView, type PublicStock } from '@/lib/stock';
import { purchaseMode } from '@/lib/pricing';
import { productHref } from '@/lib/productHref';
import { cardImageSrc, type MediaImage } from '@/lib/media';
import Sku from '@/components/ui/Sku';

export type ProductCardData = {
  id: number;
  name_fa: string;
  price_toman: number;
  seller_count?: number;
  sku: string;
  slug?: string | null;
  image_path?: string | null;
  image_original_path?: string | null;
  images?: MediaImage[] | null;
  specs_json?: string | null;
  price_on_request?: boolean | null;
} & PublicStock;

export default function ProductCard({ p, variant = 'default', channel = 'retail' }: {
  p: ProductCardData; variant?: 'default' | 'compact'; channel?: 'retail' | 'wholesale';
}) {
  const compact = variant === 'compact';
  const img = cardImageSrc(p.images?.[0] || { path: p.image_path || '', original_path: p.image_original_path });
  const name = storefrontName(p.name_fa);
  const compareAt = parseCompareAt(p.specs_json);
  const disc = discountPercent(p.price_toman, compareAt);
  const stock = stockView(p);
  const mode = purchaseMode(p);
  const wholesale = channel === 'wholesale';
  const stockLabel = mode === 'call' ? t.shop.call_for_price : stock.label;
  const stockClass = mode === 'call' ? 'ok' : stock.className;
  // Accessible name starts with the visible badge text (WCAG 2.5.3 label-in-name), then the product name.
  const aria = disc != null
    ? `${formatToman(disc)}٪ ${stockLabel} — ${name}`
    : `${stockLabel} — ${name}`;

  return (
    <article className={`card card-hover product-card micro stack${compact ? ' compact' : ''}`}>
      <Link href={productHref(p)} className="thumb" aria-label={aria}>
        <img
          src={img}
          alt={name}
          loading="lazy"
          width={400}
          height={compact ? 400 : 300}
        />
        <div className="product-badges" aria-hidden="true">
          {disc != null && <span className="badge discount">{formatToman(disc)}٪</span>}
          <span className={`badge stock ${stockClass}`}>
            {stockLabel}
          </span>
        </div>
      </Link>
      <div className="product-card-body">
        {!compact && <div className="muted sku-line"><Sku code={p.sku} /></div>}
        <Link href={productHref(p)} className="product-card-title">
          <strong className="ellipsis-2">{name}</strong>
        </Link>
        <div className="product-card-price">
          {wholesale ? (
            <div className="price">{p.price_toman == null ? 'قیمت عمده پس از تأیید فروشنده' : `از ${formatToman(p.price_toman)} تومان`}</div>
          ) : mode === 'call' ? (
            <div className="price">{t.shop.call_for_price}</div>
          ) : (
            <>
              <div className="price">
                {p.seller_count ? 'از ' : ''}{formatToman(p.price_toman)}{' '}
                <span className="toman">{t.shop.toman}</span>
              </div>
              {!compact && compareAt != null && compareAt > p.price_toman && (
                <div className="price-compare">{formatToman(compareAt)} تومان</div>
              )}
            </>
          )}
        </div>
        {!!p.seller_count && <small className="muted">{p.seller_count.toLocaleString('fa-IR')} فروشنده</small>}
        {!compact && (
          <div className="row product-card-foot">
            <Link className="btn sm" href={productHref(p)}>{t.shop.view}</Link>
          </div>
        )}
      </div>
    </article>
  );
}
