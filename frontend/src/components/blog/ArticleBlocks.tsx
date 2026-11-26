import Link from 'next/link';
import type { Block, MiniProduct } from '@/lib/plan';
import { productHref } from '@/lib/productHref';
import { storefrontName } from '@/lib/display';
import { isPriceOnRequest } from '@/lib/pricing';
import { formatToman, t } from '@/lib/i18n';
import RichInline from '@/components/shop/RichInline';
import ConsultCta from '@/components/shop/ConsultCta';

function ProductBlock({ p, note }: { p?: MiniProduct; note?: string }) {
  if (!p) return null; // unpublished / deleted product: block disappears, no gap
  return (
    <aside className="card card-hover article-product">
      <Link href={productHref(p)} className="row article-product-link">
        <img src={p.image_path || '/images/placeholders/product-demo.png?v=2'} alt="" width={96} height={96} loading="lazy" />
        <span className="stack" style={{ gap: 4, minWidth: 0 }}>
          <strong className="ellipsis-2">{storefrontName(p.name_fa)}</strong>
          {note && <span className="muted" style={{ fontSize: 'var(--text-sm)' }}>{note}</span>}
          <span className="product-card-price">{isPriceOnRequest(p) || !p.price_toman ? t.shop.call_for_price : `${formatToman(p.price_toman)} ${t.shop.toman}`}</span>
        </span>
      </Link>
    </aside>
  );
}

/** Storefront renderer for sanitized article blocks; also used by the admin live preview (same component). */
export default function ArticleBlocks({ blocks, cards }: { blocks: Block[]; cards: Record<string, MiniProduct> }) {
  let h = 0;
  return (
    <div className="article-body">
      {(blocks || []).map((b, i) => {
        switch (b.type) {
          case 'heading': {
            h += 1;
            const id = `h-${h}`;
            return b.level === 3 ? <h3 key={i} id={id}>{b.text}</h3> : <h2 key={i} id={id}>{b.text}</h2>;
          }
          case 'paragraph':
            return <p key={i}><RichInline html={b.html} /></p>;
          case 'list': {
            const items = b.items.map((x, j) => <li key={j}><RichInline html={x} /></li>);
            return b.ordered ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>;
          }
          case 'quote':
            return (
              <blockquote key={i}>
                <p><RichInline html={b.html} /></p>
                {b.cite && <cite className="muted">{b.cite}</cite>}
              </blockquote>
            );
          case 'image':
            return (
              <figure key={i} className="article-figure">
                <img src={b.src} srcSet={b.srcset || undefined} sizes="(max-width: 760px) 100vw, 720px" alt={b.alt || ''} loading="lazy" decoding="async" />
                {b.caption && <figcaption className="muted">{b.caption}</figcaption>}
              </figure>
            );
          case 'table':
            return (
              <div key={i} className="card table-wrap">
                <table className="table">
                  {b.header && b.rows.length > 0 && (
                    <thead><tr>{b.rows[0].map((c, j) => <th key={j} scope="col"><RichInline html={c} /></th>)}</tr></thead>
                  )}
                  <tbody>
                    {(b.header ? b.rows.slice(1) : b.rows).map((r, ri) => (
                      <tr key={ri}>{r.map((c, j) => <td key={j}><RichInline html={c} /></td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case 'callout':
            return (
              <div key={i} className={`article-callout tone-${b.tone || 'tip'}`} role="note">
                <RichInline html={b.html} />
              </div>
            );
          case 'product':
            return <ProductBlock key={i} p={cards[String(b.product_id)]} note={b.note} />;
          case 'cta':
            return <ConsultCta key={i} title={b.title || undefined} text={b.text ?? undefined} label={b.label || undefined} href={b.href || '/consult'} />;
          default:
            return null;
        }
      })}
    </div>
  );
}
