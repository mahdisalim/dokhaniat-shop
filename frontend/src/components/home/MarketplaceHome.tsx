import Link from 'next/link';
import ProductCard, { type ProductCardData } from '@/components/ui/ProductCard';
import SectionIcon from '@/components/sections/SectionIcon';
import ArticleCard from '@/components/blog/ArticleCard';
import type { ArticleCard as ArticleSummary } from '@/lib/plan';
import { storefrontName, storefrontText } from '@/lib/display';
import { fetchSite, fetchSections, fetchJson } from '@/lib/server-catalog';
import { sectionImage, visibleSubs, type Section } from '@/lib/sections';
import { t } from '@/lib/i18n';

/** Every block reads its copy from the content pack (site.yaml → /catalog/site); empty blocks are hidden. */
type Item = { title: string; body?: string; icon?: string };
type HomeCfg = {
  hero?: { badge?: string; title?: string; body?: string; cta_label?: string; cta_href?: string; cta2_label?: string; cta2_href?: string; image?: string };
  category_showcase?: { title?: string; body?: string; images?: Record<string, string> };
  brands?: { title?: string; items?: { name: string; logo?: string; href?: string }[] };
  products?: { new_title?: string; new_body?: string; best_title?: string; best_body?: string; empty?: string };
  why_us?: { title?: string; items?: Item[] };
  vendor_cta?: { title?: string; body?: string; cta_label?: string; cta_href?: string; image?: string };
  guides?: { title?: string; body?: string; more_label?: string; more_href?: string; fallback_image?: string };
  age_notice?: { title?: string; body?: string };
  empty_image?: string;
};
type SiteCfg = { site?: { name?: string; trust_badges?: Item[] }; home?: HomeCfg };

function ProductRail({ id, title, body, items, empty, emptyImage }: {
  id: string; title?: string; body?: string; items: ProductCardData[]; empty?: string; emptyImage?: string;
}) {
  if (!title) return null;
  return (
    <section className="mk-section" aria-labelledby={id}>
      <div className="mk-head">
        <div>
          <h2 id={id} className="mk-title">{title}</h2>
          {body && <p className="mk-sub">{body}</p>}
        </div>
        <Link href="/shop" className="mk-more">همهٔ کالاها ←</Link>
      </div>
      {items.length ? (
        <div className="grid grid-3 product-grid">{items.map((p) => <ProductCard key={p.id} p={p} />)}</div>
      ) : (
        <div className="mk-empty">
          {emptyImage && <img src={emptyImage} alt="" width={120} height={120} loading="lazy" />}
          <div>
            <strong>{empty || 'به‌زودی'}</strong>
            <div className="mk-empty-actions">
              <Link href="/shop" className="btn sm secondary">مشاهدهٔ دسته‌بندی‌ها</Link>
              <Link href="/become-vendor" className="btn sm">فروشنده شوید</Link>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

export default async function MarketplaceHome() {
  const [cfg, sectionsRaw, newest, popular, articlesRaw] = await Promise.all([
    fetchSite<SiteCfg>(),
    fetchSections<Section[]>(),
    fetchJson<ProductCardData[]>('/products?sort=newest'),
    fetchJson<ProductCardData[]>('/products?sort=popular'),
    fetchJson<ArticleSummary[]>('/articles', 60),
  ]);
  const home = cfg?.home || {};
  const hero = home.hero || {};
  const sections = Array.isArray(sectionsRaw) ? sectionsRaw : [];
  const newItems = Array.isArray(newest) ? newest.slice(0, 6) : [];
  const bestItems = Array.isArray(popular) ? popular.slice(0, 6) : [];
  const articles = Array.isArray(articlesRaw) ? articlesRaw.slice(0, 3) : [];
  const showcase = home.category_showcase || {};
  const brands = (home.brands?.items || []).filter((b) => b && b.name);
  const why = (home.why_us?.items || []).filter((x) => x && x.title);
  const badges = (cfg?.site?.trust_badges || []).filter((x) => x && x.title);
  const vendor = home.vendor_cta;
  const guides = home.guides;
  const age = home.age_notice;
  const heroImg = hero.image || '';

  return (
    <div className="stack mk-home">
      {heroImg && <link rel="preload" as="image" href={heroImg} fetchPriority="high" />}
      <section className="mk-hero" aria-label="معرفی" style={heroImg ? { ['--mk-hero-img' as string]: `url(${heroImg})` } : undefined}>
        <div className="mk-hero-copy">
          {hero.badge && <span className="mk-badge">{storefrontText(hero.badge)}</span>}
          <h1>{storefrontText(hero.title || t.home.hero_title)}</h1>
          {hero.body && <p>{storefrontText(hero.body)}</p>}
          <div className="mk-hero-actions">
            <Link className="btn lg mk-gold" href={hero.cta_href || '/shop'}>{hero.cta_label || 'مشاهدهٔ فروشگاه'}</Link>
            {hero.cta2_label && hero.cta2_href && <Link className="btn lg mk-ghost" href={hero.cta2_href}>{hero.cta2_label}</Link>}
          </div>
          {sections.length > 0 && (
            <ul className="mk-hero-cats" aria-label="دسته‌بندی‌ها">
              {sections.map((s) => (
                <li key={s.slug}><Link href={`/category/${s.slug}`}><SectionIcon name={s.icon} size={18} />{storefrontName(s.name_fa)}</Link></li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {age?.title && (
        <aside className="mk-age" role="note">
          <span className="mk-age-badge" aria-hidden>۱۸+</span>
          <div><strong>{age.title}</strong>{age.body && <span> — {age.body}</span>}</div>
        </aside>
      )}

      {sections.length > 0 && (
        <section className="mk-section" aria-labelledby="mk-cats">
          <div className="mk-head">
            <div>
              <h2 id="mk-cats" className="mk-title">{showcase.title || 'دسته‌بندی‌ها'}</h2>
              {showcase.body && <p className="mk-sub">{showcase.body}</p>}
            </div>
            <Link href="/shop" className="mk-more">فروشگاه ←</Link>
          </div>
          <div className="mk-cat-grid">
            {sections.map((s) => {
              const subs = visibleSubs(s.subcategories);
              const img = showcase.images?.[s.slug] || sectionImage(s.slug, s.image_path);
              return (
                <article key={s.slug} className="mk-cat">
                  <Link href={`/category/${s.slug}`} className="mk-cat-media" aria-label={storefrontName(s.name_fa)}>
                    <img src={img} alt="" width={400} height={300} loading="lazy" />
                    <span className="mk-cat-name"><SectionIcon name={s.icon} size={20} />{storefrontName(s.name_fa)}</span>
                  </Link>
                  {s.tagline_fa && <p className="mk-cat-tag">{storefrontText(s.tagline_fa)}</p>}
                  {subs.length > 0 && (
                    <ul className="mk-cat-subs">
                      {subs.slice(0, 6).map((x) => (
                        <li key={x.slug}><Link href={`/category/${s.slug}/${x.slug}`}>{storefrontName(x.name_fa)}</Link></li>
                      ))}
                      {subs.length > 6 && <li><Link href={`/category/${s.slug}`} className="mk-cat-all">همه ({subs.length.toLocaleString('fa-IR')})</Link></li>}
                    </ul>
                  )}
                </article>
              );
            })}
          </div>
        </section>
      )}

      {brands.length > 0 && (
        <section className="mk-section" aria-labelledby="mk-brands">
          <h2 id="mk-brands" className="mk-title">{home.brands?.title || 'برندها'}</h2>
          <ul className="mk-brands">
            {brands.map((b) => (
              <li key={b.name}>
                <Link href={b.href || `/shop?q=${encodeURIComponent(b.name)}`}>
                  {b.logo ? <img src={b.logo} alt={b.name} height={40} loading="lazy" /> : <span>{b.name}</span>}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <ProductRail id="mk-new" title={home.products?.new_title} body={home.products?.new_body} items={newItems} empty={home.products?.empty} emptyImage={home.empty_image} />

      {why.length > 0 && (
        <section className="mk-section mk-why" aria-labelledby="mk-why">
          <h2 id="mk-why" className="mk-title">{home.why_us?.title}</h2>
          <div className="mk-why-grid">
            {why.map((w) => (
              <div key={w.title} className="mk-why-item">
                <span className="mk-why-icon" aria-hidden><SectionIcon name={w.icon} size={26} /></span>
                <strong>{w.title}</strong>
                {w.body && <p>{w.body}</p>}
              </div>
            ))}
          </div>
        </section>
      )}

      {bestItems.length > 0 && newItems.length > 0 && bestItems[0]?.id !== newItems[0]?.id && (
        <ProductRail id="mk-best" title={home.products?.best_title} body={home.products?.best_body} items={bestItems} />
      )}

      {vendor?.title && (
        <section className="mk-vendor" aria-labelledby="mk-vendor" style={vendor.image ? { ['--mk-vendor-img' as string]: `url(${vendor.image})` } : undefined}>
          <div className="mk-vendor-copy">
            <h2 id="mk-vendor">{vendor.title}</h2>
            {vendor.body && <p>{vendor.body}</p>}
            <Link href={vendor.cta_href || '/become-vendor'} className="btn lg mk-gold">{vendor.cta_label || 'همکاری با ما'}</Link>
          </div>
        </section>
      )}

      {guides?.title && articles.length > 0 && (
        <section className="mk-section" aria-labelledby="mk-guides">
          <div className="mk-head">
            <div>
              <h2 id="mk-guides" className="mk-title">{guides.title}</h2>
              {guides.body && <p className="mk-sub">{guides.body}</p>}
            </div>
            <Link href={guides.more_href || '/guides'} className="mk-more">{guides.more_label || 'همه'} ←</Link>
          </div>
          <div className="grid grid-3 guides-teaser">
            {articles.map((a) => <ArticleCard key={a.slug} a={{ ...a, cover_path: a.cover_path || guides.fallback_image || null }} />)}
          </div>
        </section>
      )}

      {badges.length > 0 && (
        <section className="mk-badges" aria-label="اعتماد">
          {badges.map((b) => (
            <div key={b.title} className="mk-badge-item">
              <span className="mk-why-icon" aria-hidden><SectionIcon name={b.icon} size={22} /></span>
              <div><strong>{b.title}</strong>{b.body && <span>{b.body}</span>}</div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
