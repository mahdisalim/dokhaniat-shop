import { BRAND } from '@/lib/brand';
import Link from 'next/link';
import type { Article } from '@/lib/plan';
import { faDate } from '@/lib/plan';
import { toFaDigits } from '@/lib/display';
import ProductCard from '@/components/ui/ProductCard';
import ArticleBlocks from './ArticleBlocks';
import ArticleCard, { ARTICLE_FALLBACK_COVER } from './ArticleCard';
import ConsultCta from '@/components/shop/ConsultCta';

/** Theme avatar (brand mark) used when an article has no author profile or avatar. */
export const DEFAULT_AVATAR = '/images/avatars/default.svg';

/** Full article layout — storefront page and admin live preview render exactly this. */
export default function ArticleView({ a, preview = false }: { a: Article; preview?: boolean }) {
  const hasCta = (a.blocks || []).some((b) => b.type === 'cta');
  const toc = (a.toc || []).filter((x) => x.text);
  const showToc = toc.length > 2;
  const tocList = (
    <ol>
      {toc.map((x) => <li key={x.id} className={x.level === 3 ? 'toc-3' : undefined}><a href={`#${x.id}`}>{x.text}</a></li>)}
    </ol>
  );
  return (
    <article className="article-page">
      {!preview && (
        <nav className="breadcrumb" aria-label="مسیر صفحه">
          <ol>
            <li><Link href="/">خانه</Link></li>
            <li><Link href="/guides">بلاگ</Link></li>
            {a.category_fa && <li><Link href={`/guides?category=${encodeURIComponent(a.category_fa)}`}>{a.category_fa}</Link></li>}
          </ol>
        </nav>
      )}
      <header className="article-head">
        {a.category_fa && (preview
          ? <span className="article-cat">{a.category_fa}</span>
          : <Link className="article-cat" href={`/guides?category=${encodeURIComponent(a.category_fa)}`}>{a.category_fa}</Link>)}
        <h1>{a.title_fa || 'بدون عنوان'}</h1>
        {a.excerpt_fa && <p className="article-lead">{a.excerpt_fa}</p>}
        <div className="article-byline">
          <img className="author-avatar" src={a.author?.avatar_url || DEFAULT_AVATAR} alt="" width={44} height={44} decoding="async" />
          <div>
            <strong>{a.author?.name_fa || a.author_fa || `تیم ${BRAND.name}`}</strong>
            <span className="muted article-meta">
              {[a.published_at ? faDate(a.published_at) : '', a.reading_minutes ? `${toFaDigits(a.reading_minutes)} دقیقه مطالعه` : ''].filter(Boolean).join(' · ')}
            </span>
          </div>
        </div>
      </header>
      <img className="article-cover" src={a.cover_path || ARTICLE_FALLBACK_COVER} srcSet={a.cover_path ? a.cover_srcset || undefined : undefined}
        sizes="(max-width: 900px) 100vw, 900px" alt="" width={1200} height={750} fetchPriority="high" decoding="async" />

      <div className={`article-layout${showToc ? ' has-toc' : ''}`}>
        {showToc && (
          <aside className="article-aside">
            <details className="card article-toc" open>
              <summary>فهرست مطالب</summary>
              {tocList}
            </details>
          </aside>
        )}
        <div className="article-main stack">
          <ArticleBlocks blocks={a.blocks || []} cards={a.product_cards || {}} />
          {(a.tag_links?.length || a.tags?.length || 0) > 0 && (
            <ul className="article-tags" aria-label="برچسب‌ها">
              {a.tag_links?.length
                ? a.tag_links.map((t) => (
                  <li key={t.slug}>{preview ? <span className="chip">#{t.name}</span>
                    : <Link className="chip" href={`/guides/tag/${encodeURIComponent(t.slug)}`}>#{t.name}</Link>}</li>))
                : a.tags!.map((t) => <li key={t}><span className="chip">#{t}</span></li>)}
            </ul>
          )}
          {!hasCta && <ConsultCta />}
        </div>
      </div>

      {(a.products || []).length > 0 && (
        <section className="stack article-wide" aria-labelledby="art-prod-h">
          <h2 id="art-prod-h" className="block-title">محصولات مرتبط</h2>
          <div className="related-row">
            {a.products.map((p) => <ProductCard key={p.id} p={p as any} variant="compact" />)}
          </div>
        </section>
      )}
      {(a.related || []).length > 0 && (
        <section className="stack article-wide" aria-labelledby="art-rel-h">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2 id="art-rel-h" className="block-title">مقاله‌های مرتبط</h2>
            {!preview && <Link href="/guides" className="block-more">همهٔ مقالات ←</Link>}
          </div>
          <ul className="article-grid">
            {a.related!.map((r) => <li key={r.slug}><ArticleCard a={r} linked={!preview} /></li>)}
          </ul>
        </section>
      )}
    </article>
  );
}
