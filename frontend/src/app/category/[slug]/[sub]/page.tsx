import { cookies } from 'next/headers';
import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import Link from 'next/link';
import Breadcrumb from '@/components/sections/Breadcrumb';
import { SectionHero, InfoColumns, ProductsBlock, ProjectsBlock, ConsultBand, KitsBlock, type KitData } from '@/components/sections/SectionBlocks';
import SectionIcon from '@/components/sections/SectionIcon';
import BuilderClient from '@/app/builder/BuilderClient';
import { fetchBuilderMeta, fetchJson, fetchSite, fetchSubsection } from '@/lib/server-catalog';
import { FEATURES } from '@/lib/features';
import { consultCopy, consultHref, sectionImage, type Subsection } from '@/lib/sections';
import { storefrontName } from '@/lib/display';
import '@/styles/sections.css';
import TasteCategoryBanner from '@/components/taste/TasteCategoryBanner';
import type { TastePlacements } from '@/lib/tastePlacements';

export const dynamic = 'force-dynamic';

export async function generateMetadata(props: { params: Promise<{ slug: string; sub: string }> }): Promise<Metadata> {
  const params = await props.params;
  const s = await fetchSubsection<Subsection>(params.slug, params.sub);
  if (!s) return { title: 'زیربخش پیدا نشد', robots: { index: false } };
  return {
    title: `${storefrontName(s.name_fa)} | ${storefrontName(s.section.name_fa)}`,
    description: s.tagline_fa || s.description_fa,
    alternates: { canonical: `/category/${params.slug}/${params.sub}` },
    openGraph: { title: storefrontName(s.name_fa), description: s.tagline_fa || s.description_fa || undefined, url: `/category/${params.slug}/${params.sub}` },
  };
}

export default async function SubsectionPage(props: { params: Promise<{ slug: string; sub: string }> }) {
  const params = await props.params;
  const cookieStore = await cookies();
  const channel = FEATURES.wholesale && cookieStore.get('buy_mode')?.value === 'wholesale' ? 'wholesale' : 'retail';
  const raw = await fetchSubsection<Subsection>(params.slug, params.sub, channel);
  if (!raw) notFound();
  const site = FEATURES.tasteTest ? await fetchSite<{ site?: { taste_placements?: TastePlacements } }>() : null;
  // package builder is a feature-flagged legacy tool
  const s = { ...raw, show_builder: FEATURES.smartPlanner && raw.show_builder };
  const [meta, kits] = await Promise.all([
    s.show_builder ? fetchBuilderMeta() : Promise.resolve(null),
    fetchJson<KitData[]>(`/kits?context=${encodeURIComponent(s.slug)}`, 60).then((r) => r || []),
  ]);
  const type = s.consult_type_effective;
  const copy = consultCopy(type);
  const cHref = consultHref(type, `${s.section.slug}/${s.slug}`);
  const isProjects = s.page_kind === 'projects';
  const actions = s.show_builder
    ? [{ label: 'شروع طراحی پکیج', href: '#builder' }, { label: 'مشاوره با کارشناس', href: cHref, variant: 'ghost' as const }]
    : [{ label: 'مشاهدهٔ کالاها و فیلترها', href: `/shop?category_slug=${s.section.slug}&sub=${s.slug}` }, { label: copy.label, href: cHref, variant: 'ghost' as const }];

  return (
    <div className="stack sec-page">
      <Breadcrumb
        items={[
          FEATURES.projects ? { label: 'محصولات و راهکارها', href: '/solutions' } : { label: 'فروشگاه', href: '/shop' },
          { label: storefrontName(s.section.name_fa), href: `/category/${s.section.slug}` },
          { label: storefrontName(s.name_fa) },
        ]}
      />
      <TasteCategoryBanner categorySlug={s.section.slug} placements={site?.site?.taste_placements} />

      <nav className="sibling-nav" aria-label={`زیربخش‌های ${storefrontName(s.section.name_fa)}`}>
        <ul>
          {s.siblings.map((x) => (
            <li key={x.slug}>
              <Link
                href={`/category/${s.section.slug}/${x.slug}`}
                className={`sibling-chip${x.slug === s.slug ? ' is-current' : ''}`}
                aria-current={x.slug === s.slug ? 'page' : undefined}
              >
                <SectionIcon name={x.icon} size={16} />
                {storefrontName(x.name_fa)}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <SectionHero
        eyebrow={storefrontName(s.section.name_fa)}
        icon={s.icon}
        title={s.name_fa}
        tagline={s.tagline_fa}
        body={s.description_fa}
        image={sectionImage(s.section.slug, s.image_path)}
        actions={actions}
      />

      {s.show_builder && (
        <section id="builder" className="builder-embed card" aria-label="خانهٔ هوشمند من">
          <BuilderClient initialMeta={meta} embedded />
        </section>
      )}

      <InfoColumns applications={s.applications} benefits={s.benefits} />

      {!isProjects && <KitsBlock kits={kits} consultHref={cHref} />}

      {isProjects ? (
        <ProjectsBlock projects={s.projects} title="نمونه‌کارها و مطالعات موردی" showEmpty moreHref={`/projects?section=${s.section.slug}`} />
      ) : (
        <>
          <ProductsBlock channel={channel}
            products={s.products}
            title={s.show_builder ? 'محصولات قابل استفاده در خانه هوشمند' : 'کالاهای این زیربخش'}
            moreHref={`/shop?category_slug=${s.section.slug}&sub=${s.slug}`}
            consultHref={cHref}
          />
          {FEATURES.projects && <ProjectsBlock projects={s.projects} />}
        </>
      )}

      <ConsultBand title={copy.title} body={copy.body} href={cHref} label={copy.label} />
    </div>
  );
}
