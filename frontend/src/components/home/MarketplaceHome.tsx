import Link from 'next/link';
import ProductCard, { type ProductCardData } from '@/components/ui/ProductCard';
import SectionIcon from '@/components/sections/SectionIcon';
import ArticleCard from '@/components/blog/ArticleCard';
import type { ArticleCard as ArticleSummary } from '@/lib/plan';
import { storefrontName, storefrontText } from '@/lib/display';
import { fetchSite, fetchSections, fetchJson } from '@/lib/server-catalog';
import { sectionImage, visibleSubs, type Section } from '@/lib/sections';
import { t } from '@/lib/i18n';
import { FEATURES } from '@/lib/features';
import TasteHomePersonalized from '@/components/taste/TasteHomePersonalized';
import { placementOn, type TastePlacements } from '@/lib/tastePlacements';

/** Every block reads its copy from the content pack (site.yaml → /catalog/site); empty blocks are hidden.
 *  Trust / Enamad badges live in the footer (site.trust_badges), so they are not repeated here. */
type Item = { title: string; body?: string; icon?: string };
type HomeCfg = {
  hero?: { badge?: string; title?: string; body?: string; cta_label?: string; cta_href?: string; cta2_label?: string; cta2_href?: string; image?: string };
  category_showcase?: { title?: string; body?: string; images?: Record<string, string> };
  taste_tools?: { title?: string; body?: string; taste_label?: string; builder_label?: string };
  brands?: { title?: string; items?: { name: string; logo?: string; href?: string }[] };
  products?: { new_title?: string; new_body?: string; best_title?: string; best_body?: string; empty?: string };
  why_us?: { title?: string; items?: Item[] };
  guides?: { title?: string; body?: string; more_label?: string; more_href?: string; fallback_image?: string };
  age_notice?: { title?: string; body?: string };
  empty_image?: string;
};
type SiteCfg = { site?: { name?: string; trust_badges?: Item[]; taste_placements?: TastePlacements }; home?: HomeCfg };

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
              <Link href="/#mk-cats" className="btn sm secondary">مشاهدهٔ دسته‌بندی‌ها</Link>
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
  const tasteTools = home.taste_tools || {};
  const brands = (home.brands?.items || []).filter((b) => b && b.name);
  const why = (home.why_us?.items || []).filter((x) => x && x.title);
  const guides = home.guides;
  const age = home.age_notice;
  const heroImg = hero.image || '';
  const heroLinksToSellerSignup = hero.cta_href?.startsWith('/become-vendor');
  const primaryHref = heroLinksToSellerSignup ? '/shop' : hero.cta_href || '/shop';
  const primaryLabel = heroLinksToSellerSignup ? 'مشاهدهٔ فروشگاه' : hero.cta_label || 'مشاهدهٔ فروشگاه';

  return (
    <div className="stack mk-home">
      {heroImg && <link rel="preload" as="image" href={heroImg} fetchPriority="high" />}
      <section className="mk-hero" aria-label="معرفی" style={heroImg ? { ['--mk-hero-img' as string]: `url(${heroImg})` } : undefined}>
        <div className="mk-hero-copy">
          {hero.badge && <span className="mk-badge">{storefrontText(hero.badge)}</span>}
          <h1>{storefrontText(hero.title || t.home.hero_title)}</h1>
          {hero.body && <p>{storefrontText(hero.body)}</p>}
          <div className="mk-hero-actions">
            <Link className="btn lg mk-gold" href={primaryHref}>{primaryLabel}</Link>
            {hero.cta2_label && hero.cta2_href && !hero.cta2_href.startsWith('/become-vendor') && <Link className="btn lg mk-ghost" href={hero.cta2_href}>{hero.cta2_label}</Link>}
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

      {(FEATURES.tasteTest && placementOn(cfg?.site?.taste_placements, 'home_taste_test') ||
        FEATURES.hookahBuilder && placementOn(cfg?.site?.taste_placements, 'home_hookah_builder')) && (
        <section className="mk-section taste-tools" aria-labelledby="mk-taste-tools">
          <div className="mk-head">
            <div>
              <h2 id="mk-taste-tools" className="mk-title">{tasteTools.title || 'برای انتخاب بهتر راهنمایی بگیرید'}</h2>
              {tasteTools.body && <p className="mk-sub">{tasteTools.body}</p>}
            </div>
          </div>
          <div className="taste-tools-actions">
            {FEATURES.tasteTest && placementOn(cfg?.site?.taste_placements, 'home_taste_test') && (
              <Link className="btn" href="/taste-test">{tasteTools.taste_label || 'شروع تست طعم‌شناسی'}</Link>
            )}
            {FEATURES.hookahBuilder && placementOn(cfg?.site?.taste_placements, 'home_hookah_builder') && (
              <Link className="btn secondary" href="/hookah-builder">{tasteTools.builder_label || 'ساخت ست قلیان'}</Link>
            )}
          </div>
        </section>
      )}

      {FEATURES.tasteTest && <TasteHomePersonalized />}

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

    </div>
  );
}
