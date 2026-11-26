import Link from 'next/link';
import type { ArticleCard as A } from '@/lib/plan';
import { toFaDigits } from '@/lib/display';
import { faDate } from '@/lib/plan';

export const ARTICLE_FALLBACK_COVER = '/images/sections/smart-building.svg';

/** Blog card. `featured` = wide hero card for the newest article on /guides. */
export default function ArticleCard({ a, linked = true, featured = false }: { a: A; linked?: boolean; featured?: boolean }) {
  const meta = [a.published_at ? faDate(a.published_at) : '', a.reading_minutes ? `${toFaDigits(a.reading_minutes)} دقیقه مطالعه` : ''].filter(Boolean);
  const tags = (a.tag_links || []).slice(0, featured ? 4 : 2);
  const inner = (
    <>
      <div className="article-card-media">
        <img src={a.cover_path || ARTICLE_FALLBACK_COVER} srcSet={a.cover_path ? a.cover_srcset || undefined : undefined}
          sizes={featured ? '(max-width: 760px) 100vw, 640px' : '(max-width: 760px) 100vw, 380px'}
          alt="" width={featured ? 960 : 480} height={featured ? 600 : 300} loading={featured ? 'eager' : 'lazy'} decoding="async" />
        {a.category_fa && <span className="article-card-cat">{a.category_fa}</span>}
      </div>
      <div className="proj-body article-card-body">
        {featured && <span className="article-card-kicker">تازه‌ترین مقاله</span>}
        <strong className="article-card-title">
          {linked ? <Link href={`/guides/${a.slug}`} className="article-card-link">{a.title_fa}</Link> : a.title_fa}
        </strong>
        {a.excerpt_fa && <p className={`muted ${featured ? 'ellipsis-3' : 'ellipsis-2'}`} style={{ margin: 0 }}>{a.excerpt_fa}</p>}
        {linked && tags.length > 0 && (
          <span className="article-card-tags">
            {tags.map((t) => <Link key={t.slug} href={`/guides/tag/${encodeURIComponent(t.slug)}`} className="article-card-tag">#{t.name}</Link>)}
          </span>
        )}
        <span className="muted article-meta article-card-meta">
          {meta.map((m, i) => <span key={i}>{m}</span>)}
          {linked && <span className="article-card-more" aria-hidden="true">ادامهٔ مطلب ←</span>}
        </span>
      </div>
    </>
  );
  const cls = `proj-card card article-card${featured ? ' article-card--featured' : ''}`;
  return linked
    ? <article className={`${cls} card-hover is-linked`}>{inner}</article>
    : <div className={cls}>{inner}</div>;
}
