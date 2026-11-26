import { BRAND } from '@/lib/brand';
import Link from 'next/link';
import { t } from '@/lib/i18n';
import ProductCard, { ProductCardData } from '@/components/ui/ProductCard';
import Reveal from '@/components/motion/Reveal';
import SectionIcon from '@/components/sections/SectionIcon';
import { storefrontText, storefrontName, toFaDigits } from '@/lib/display';
import { fetchSite, fetchSections, fetchProducts, fetchProjects, fetchJson } from '@/lib/server-catalog';
import ArticleCard from '@/components/blog/ArticleCard';
import type { ArticleCard as ArticleSummary } from '@/lib/plan';
import { BUILDER_HREF, consultHref, sectionImage, visibleSubs, type ProjectSummary, type Section } from '@/lib/sections';
import '@/styles/home.css';
import '@/styles/sections.css';

type Feature = { title: string; body: string; icon?: string };
type Trust = { title: string; body: string };

type SitePayload = {
  site: { name: string; tagline?: string };
  home: {
    hero: {
      title: string; body: string; cta_label: string; cta_href: string;
      cta2_label?: string; cta2_href?: string; image: string; badge?: string;
    };
    builder_cta?: { title: string; body: string; steps?: string[]; cta_label?: string; cta_href?: string };
    how_it_works?: { title?: string; body?: string; steps?: { title: string; body?: string; icon?: string }[]; more_label?: string; more_href?: string };
    consult?: { title: string; body: string };
    features?: Feature[];
    trust?: Trust[];
    sections: { id: string; title: string; body: string }[];
  };
};

// Generic default for «چطور کار می‌کند»; admin can rewrite or hide it (empty steps) from «محتوای سایت».
const HOW_DEFAULT = {
  title: 'خانهٔ هوشمند چطور کار می‌کند؟',
  body: '',
  steps: [
    { title: 'فرمان می‌دهید', body: 'با کلید لمسی، پنل لمسی یا اپلیکیشن.', icon: 'switch' },
    { title: 'سیستم اجرا می‌کند', body: 'فرمان در تجهیزات سیستم به روشن و خاموش شدن چراغ‌ها، تنظیم دما یا حرکت پرده تبدیل می‌شود.', icon: 'module' },
    { title: 'همه‌چیز به هم وصل است', body: 'تجهیزات با هم در ارتباط‌اند تا از هر نقطه یا با سناریو کنترل شوند.', icon: 'home' },
    { title: 'طراحی با مشاوره', body: 'تجهیزات و زیرساخت لازم برای خانهٔ شما در مشاوره مشخص می‌شود.', icon: 'people' },
  ],
  more_label: '',
  more_href: '',
};

const ICON: Record<string, string> = { design: 'sparkle', support: 'people', shield: 'shield', edit: 'module' };

const PROJECT_TYPES = [
  { type: 'bms', label: 'BMS ساختمان', icon: 'dashboard', from: 'smart-building/bms' },
  { type: 'hotel', label: 'هتل (GRMS)', icon: 'hotel', from: 'smart-building/hotel-grms' },
  { type: 'industrial', label: 'پروژهٔ صنعتی', icon: 'factory', from: 'industrial' },
  { type: 'solar', label: 'نیروگاه خورشیدی', icon: 'sun', from: 'solar' },
  { type: 'smart_lock', label: 'دستگیرهٔ هوشمند', icon: 'lock', from: 'smart-lock' },
];

/** Legacy solutions-style home page (package builder, projects). Shown only with FEATURE_SMART_PLANNER. */
export default async function LegacyHome() {
  const [site, sectionsRaw, productsRaw, projectsRaw, articlesRaw] = await Promise.all([
    fetchSite<SitePayload>(),
    fetchSections<Section[]>(),
    fetchProducts<ProductCardData[]>(),
    fetchProjects<ProjectSummary[]>(),
    fetchJson<ArticleSummary[]>('/articles', 60),
  ]);

  const sections = Array.isArray(sectionsRaw) ? sectionsRaw : [];
  const products = Array.isArray(productsRaw) ? productsRaw.slice(0, 6) : [];
  const articles = Array.isArray(articlesRaw) ? articlesRaw.slice(0, 3) : [];
  const projects = Array.isArray(projectsRaw) ? projectsRaw.slice(0, 3) : [];
  const hero = site?.home?.hero;
  const builder = site?.home?.builder_cta;
  const consult = site?.home?.consult;
  const features = site?.home?.features || [];
  const trust = site?.home?.trust || [];
  const sec = (id: string) => site?.home?.sections?.find((s) => s.id === id);
  const how = site?.home?.how_it_works ? { ...HOW_DEFAULT, ...site.home.how_it_works } : HOW_DEFAULT;
  const howSteps = (how.steps || []).filter((x) => x && x.title);
  const heroSrc = hero?.image || '/images/banners/hero-mesh.png';

  return (
    <div className="stack home-stack">
      <link rel="preload" as="image" href={heroSrc} fetchPriority="high" />
      <section className="home-hero" aria-label="معرفی">
        <div className="home-hero-copy">
          <span className="badge" style={{ background: 'rgba(255,255,255,.15)', color: 'white' }}>
            {storefrontText(hero?.badge || site?.site?.name || t.brand)}
          </span>
          <h1>{storefrontText(hero?.title || t.home.hero_title)}</h1>
          <p>{storefrontText(hero?.body || t.home.hero_body)}</p>
          <div className="home-hero-actions">
            <Link className="btn lg on-dark" href={hero?.cta_href || BUILDER_HREF}>
              {storefrontText(hero?.cta_label || 'طراحی خانهٔ هوشمند من')}
            </Link>
            <Link className="btn lg ghost-light" href={hero?.cta2_href || '/consult'}>
              {storefrontText(hero?.cta2_label || 'درخواست مشاوره')}
            </Link>
          </div>
          {sections.length > 0 && (
            <ul className="hero-pillars" aria-label="بخش‌های اصلی">
              {sections.map((s) => (
                <li key={s.slug}>
                  <Link href={`/category/${s.slug}`}>
                    <SectionIcon name={s.icon} size={18} />
                    {storefrontName(s.name_fa)}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="home-hero-visual" aria-hidden="true">
          <img src={heroSrc} alt="" width={700} height={420} decoding="async" fetchPriority="high" />
        </div>
      </section>

      <section className="stack" aria-labelledby="pillars-h">
        <div className="section-head">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2 id="pillars-h">{storefrontText(sec('pillars')?.title || `محورهای ${BRAND.name}`)}</h2>
            <Link href="/solutions" className="block-more">همهٔ راهکارها ←</Link>
          </div>
          {sec('pillars')?.body && <p className="muted" style={{ margin: 0 }}>{storefrontText(sec('pillars')?.body)}</p>}
        </div>
        <div className="pillars">
          {sections.map((s, i) => {
            const subs = visibleSubs(s.subcategories);
            const shown = subs.slice(0, 4);
            return (
              <Reveal key={s.slug} delay={i * 60} className="pillar card card-hover">
                <Link href={`/category/${s.slug}`} className="pillar-main">
                  <img src={sectionImage(s.slug, s.image_path)} alt={storefrontName(s.name_fa)} width={480} height={300} loading="lazy" />
                  <span className="pillar-icon" aria-hidden="true"><SectionIcon name={s.icon} /></span>
                  <h3>{storefrontName(s.name_fa)}</h3>
                  <p className="muted">{storefrontText(s.tagline_fa)}</p>
                </Link>
                {shown.length > 0 ? (
                  <ul className="pillar-subs" aria-label={`زیربخش‌های ${storefrontName(s.name_fa)}`}>
                    {shown.map((x) => (
                      <li key={x.slug}><Link href={`/category/${s.slug}/${x.slug}`}>{storefrontName(x.name_fa)}</Link></li>
                    ))}
                    {subs.length > shown.length && (
                      <li><Link href={`/category/${s.slug}`} className="pillar-more">+{toFaDigits(subs.length - shown.length)} زیربخش دیگر</Link></li>
                    )}
                  </ul>
                ) : (
                  <ul className="pillar-subs"><li><Link href={`/category/${s.slug}`}>مشاهدهٔ انواع</Link></li></ul>
                )}
              </Reveal>
            );
          })}
          {!sections.length && <p className="muted">بخش‌ها در دسترس نیستند.</p>}
        </div>
      </section>

      {howSteps.length > 0 && (
        <Reveal as="section" className="stack" aria-labelledby="how-h">
          <div className="section-head">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2 id="how-h">{storefrontText(how.title || HOW_DEFAULT.title)}</h2>
              {how.more_href && <Link href={how.more_href} className="block-more">{storefrontText(how.more_label || 'بیشتر بخوانید')} ←</Link>}
            </div>
            {how.body && <p className="muted" style={{ margin: 0 }}>{storefrontText(how.body)}</p>}
          </div>
          <ol className="feature-strip how-steps">
            {howSteps.map((st, i) => (
              <li key={`${i}-${st.title}`} className="feature-tile">
                <div className="feature-icon" aria-hidden><SectionIcon name={st.icon || 'sparkle'} /></div>
                <strong><span className="sr-only">{`مرحلهٔ ${toFaDigits(i + 1)}: `}</span>{storefrontText(st.title)}</strong>
                {st.body && <p className="muted" style={{ margin: '0.35rem 0 0', fontSize: 'var(--text-sm)' }}>{storefrontText(st.body)}</p>}
              </li>
            ))}
          </ol>
        </Reveal>
      )}

      <Reveal as="section" className="builder-band" aria-labelledby="builder-h">
        <div className="builder-band-copy">
          <span className="badge" style={{ background: 'rgba(255,255,255,.15)', color: '#fff' }}>ابزار طراحی پکیج</span>
          <h2 id="builder-h">{storefrontText(builder?.title || 'خانهٔ هوشمند من')}</h2>
          <p>{storefrontText(builder?.body || 'سه پکیج اقتصادی، استاندارد و حرفه‌ای از محصولات موجود فروشگاه دریافت کنید.')}</p>
          <Link href={builder?.cta_href || BUILDER_HREF} className="btn lg on-dark">{storefrontText(builder?.cta_label || 'شروع طراحی پکیج')}</Link>
        </div>
        <ol className="builder-band-steps">
          {(builder?.steps || ['بودجه و نوع خانه', 'اتاق‌ها و وضعیت ساختمان', 'اولویت‌های شما', 'سه پکیج قابل ویرایش']).map((st, i) => (
            <li key={st}><span className="cs-num" aria-hidden="true">{toFaDigits(i + 1)}</span><span>{storefrontText(st)}</span></li>
          ))}
        </ol>
      </Reveal>

      <Reveal as="section" className="stack">
        <div className="section-head">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2>{storefrontText(sec('offers')?.title || t.home.offers_title)}</h2>
            <Link href="/shop" className="block-more">{t.shop.title} ←</Link>
          </div>
          {sec('offers')?.body && <p className="muted" style={{ margin: 0 }}>{storefrontText(sec('offers')?.body)}</p>}
        </div>
        {products.length > 0 ? (
          <div className="grid grid-3 product-grid">
            {products.map((p, i) => (
              <Reveal key={p.id} delay={i * 50}>
                <ProductCard p={p} />
              </Reveal>
            ))}
          </div>
        ) : (
          <div className="sec-empty card">
            <div className="sec-empty-icon" aria-hidden="true"><SectionIcon name="module" size={32} /></div>
            <div className="stack" style={{ gap: '0.35rem' }}>
              <strong>محصولات فروشگاه به‌زودی اضافه می‌شوند</strong>
              <p className="muted" style={{ margin: 0 }}>فهرست محصولات در حال تکمیل است. تا آن زمان می‌توانید خانهٔ هوشمند خود را بچینید یا برای انتخاب تجهیزات درخواست مشاوره ثبت کنید.</p>
            </div>
            <div className="row" style={{ justifyContent: 'center' }}>
              <Link className="btn" href={consultHref('general')}>درخواست مشاوره</Link>
              <Link className="btn secondary" href={BUILDER_HREF}>خانهٔ هوشمند من</Link>
            </div>
          </div>
        )}
      </Reveal>

      {articles.length > 0 && (
        <Reveal as="section" className="stack home-blog" aria-labelledby="home-blog-h">
          <div className="section-head">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2 id="home-blog-h">آخرین مقالات</h2>
              <Link href="/guides" className="block-more">همهٔ مقالات ←</Link>
            </div>
            <p className="muted" style={{ margin: 0 }}>راهنماهای کوتاه و دقیق دربارهٔ خانه و ساختمان هوشمند</p>
          </div>
          <ul className="article-grid">
            {articles.map((a, i) => (
              <li key={a.slug}><Reveal delay={i * 60}><ArticleCard a={a} /></Reveal></li>
            ))}
          </ul>
        </Reveal>
      )}

      <Reveal as="section" className="consult-types card" aria-labelledby="ct-h">
        <div className="stack" style={{ gap: '0.35rem' }}>
          <h2 id="ct-h" style={{ margin: 0 }}>{storefrontText(consult?.title || 'پروژهٔ بزرگ‌تری دارید؟')}</h2>
          <p className="muted" style={{ margin: 0 }}>{storefrontText(consult?.body || 'فرم کوتاه مخصوص پروژه‌تان را پر کنید.')}</p>
        </div>
        <ul className="ct-list">
          {PROJECT_TYPES.map((p) => (
            <li key={p.type}>
              <Link href={consultHref(p.type, p.from)} className="ct-item">
                <span className="sub-icon" aria-hidden="true"><SectionIcon name={p.icon} /></span>
                <span>{p.label}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Reveal>

      {projects.length > 0 && (
        <Reveal as="section" className="stack">
          <div className="section-head">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2>{storefrontText(sec('projects')?.title || 'پروژه‌های اجراشده')}</h2>
              <Link href="/projects" className="block-more">همهٔ پروژه‌ها ←</Link>
            </div>
          </div>
          <ul className="proj-grid">
            {projects.map((p) => (
              <li key={p.id}>
                <Link href={`/projects/${p.slug}`} className="proj-card card card-hover">
                  <img src={p.cover_path || '/images/sections/smart-building.svg'} alt={storefrontName(p.title_fa)} width={480} height={300} loading="lazy" />
                  <div className="proj-body">
                    <strong>{storefrontName(p.title_fa)}</strong>
                    {p.city_fa && <span className="muted">{p.city_fa}</span>}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        </Reveal>
      )}

      {!!features.length && (
        <Reveal as="section" className="stack">
          <div className="section-head">
            <h2>{storefrontText(sec('features')?.title || `چرا ${BRAND.name}؟`)}</h2>
            {sec('features')?.body && <p className="muted" style={{ margin: 0 }}>{storefrontText(sec('features')?.body)}</p>}
          </div>
          <div className="feature-strip">
            {features.map((f, i) => (
              <Reveal key={f.title} delay={i * 70} className="feature-tile">
                <div className="feature-icon" aria-hidden><SectionIcon name={ICON[f.icon || ''] || 'sparkle'} /></div>
                <strong>{storefrontText(f.title)}</strong>
                <p className="muted" style={{ margin: '0.35rem 0 0', fontSize: 'var(--text-sm)' }}>{storefrontText(f.body)}</p>
              </Reveal>
            ))}
          </div>
        </Reveal>
      )}

      {!!trust.length && (
        <Reveal as="section" className="stack" aria-label={storefrontText(sec('trust')?.title || 'اعتماد')}>
          <div className="trust-row">
            {trust.map((item, i) => (
              <Reveal key={item.title} delay={i * 60} className="trust-badge">
                <span className="mark" aria-hidden>{toFaDigits(i + 1)}</span>
                <div>
                  <strong>{storefrontText(item.title)}</strong>
                  <div className="muted" style={{ fontSize: 'var(--text-sm)' }}>{storefrontText(item.body)}</div>
                </div>
              </Reveal>
            ))}
          </div>
        </Reveal>
      )}

      <Reveal as="section" className="cta-band" aria-label="فراخوان اقدام">
        <h2 style={{ margin: 0 }}>{storefrontText(sec('cta')?.title || 'از کجا شروع کنیم؟')}</h2>
        <p>{storefrontText(sec('cta')?.body || 'برای خانه، پکیج پیشنهادی بگیرید؛ برای پروژه‌های بزرگ‌تر، درخواست مشاوره ثبت کنید.')}</p>
        <div className="row">
          <Link className="btn lg on-dark" href={BUILDER_HREF}>خانهٔ هوشمند من</Link>
          <Link className="btn lg on-dark-ghost" href="/consult">درخواست مشاوره</Link>
        </div>
      </Reveal>

      <Reveal as="section" className="enamad-box">
        {storefrontText(sec('enamad')?.body || t.home.enamad_placeholder)}
      </Reveal>
    </div>
  );
}
