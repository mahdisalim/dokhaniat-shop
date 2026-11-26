import { BRAND } from '@/lib/brand';
import Link from 'next/link';
import type { ArticleCard as A } from '@/lib/plan';
import ArticleCard from '@/components/blog/ArticleCard';
import ConsultCta from '@/components/shop/ConsultCta';
import SectionIcon from '@/components/sections/SectionIcon';
import { toFaDigits } from '@/lib/display';

export type TagCount = { name_fa: string; slug: string; count: number };
export type CatCount = { name_fa: string; count: number };

/** Shared /guides listing (all, by category, or by tag). */
export default function GuidesListing({ articles, cats, tags, cat = '', tag = null }:
  { articles: A[]; cats: CatCount[]; tags: TagCount[]; cat?: string; tag?: TagCount | null }) {
  const total = tag ? articles.length : (cats.reduce((n, c) => n + c.count, 0) || articles.length);
  const [featured, ...rest] = articles;
  return (
    <div className="stack fade-up guides-page">
      <nav className="breadcrumb" aria-label="مسیر صفحه">
        <ol>
          <li><Link href="/">خانه</Link></li>
          <li>{cat || tag ? <Link href="/guides">بلاگ</Link> : <span aria-current="page">بلاگ</span>}</li>
          {cat && <li><span aria-current="page">{cat}</span></li>}
          {tag && <li><span aria-current="page">#{tag.name_fa}</span></li>}
        </ol>
      </nav>

      <header className="guides-hero">
        <div className="guides-hero-text">
          <span className="guides-hero-kicker"><SectionIcon name="sparkle" size={16} /> بلاگ {BRAND.name}</span>
          <h1>{tag ? `مقاله‌های برچسب «${tag.name_fa}»` : cat || 'راهنماها و مقاله‌های هوشمندسازی'}</h1>
          <p>{tag ? `همهٔ راهنماها و مقاله‌های ${BRAND.name} دربارهٔ ${tag.name_fa}. ` : ''}آموزش‌های کاربردی دربارهٔ خانه و ساختمان هوشمند، سیستم‌های مدیریت ساختمان و انتخاب درست تجهیزات؛ ساده، دقیق و بدون اغراق.</p>
          {total > 0 && <span className="guides-hero-count">{toFaDigits(total)} مقاله</span>}
        </div>
      </header>

      {cats.length > 0 && (
        <nav className="guides-chips" aria-label="دسته‌بندی مقاله‌ها">
          <Link className={`chip ${!cat && !tag ? 'active' : ''}`} href="/guides" aria-current={!cat && !tag ? 'page' : undefined}>همه</Link>
          {cats.map((c) => (
            <Link key={c.name_fa} className={`chip ${cat === c.name_fa ? 'active' : ''}`} href={`/guides?category=${encodeURIComponent(c.name_fa)}`}
              aria-current={cat === c.name_fa ? 'page' : undefined}>{c.name_fa} <span className="chip-count">{toFaDigits(c.count)}</span></Link>
          ))}
        </nav>
      )}

      {tags.length > 0 && (
        <nav className="guides-tags" aria-label="برچسب‌های پرکاربرد">
          <span className="guides-tags-label">برچسب‌ها:</span>
          {tags.slice(0, 10).map((t) => (
            <Link key={t.slug} className={`chip ${tag?.slug === t.slug ? 'active' : ''}`} href={`/guides/tag/${encodeURIComponent(t.slug)}`}
              aria-current={tag?.slug === t.slug ? 'page' : undefined}>#{t.name_fa} <span className="chip-count">{toFaDigits(t.count)}</span></Link>
          ))}
        </nav>
      )}

      {featured ? (
        <>
          <ArticleCard a={featured} featured />
          {rest.length > 0 && (
            <section className="stack" aria-labelledby="guides-more-h">
              <h2 id="guides-more-h" className="block-title">مقاله‌های دیگر</h2>
              <ul className="article-grid">
                {rest.map((a) => <li key={a.slug}><ArticleCard a={a} /></li>)}
              </ul>
            </section>
          )}
          <ConsultCta />
        </>
      ) : (
        <div className="sec-empty card">
          <div className="sec-empty-icon" aria-hidden="true"><SectionIcon name="sparkle" size={32} /></div>
          <div className="stack" style={{ gap: '0.35rem' }}>
            <strong>به‌زودی</strong>
            <p className="muted" style={{ margin: 0 }}>مقاله‌های آموزشی به‌زودی منتشر می‌شوند. تا آن زمان، برای پرسش‌هایتان درخواست مشاوره ثبت کنید.</p>
          </div>
          <Link href="/consult" className="btn">درخواست مشاوره</Link>
        </div>
      )}
    </div>
  );
}
