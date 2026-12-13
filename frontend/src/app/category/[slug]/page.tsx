import { cookies } from 'next/headers';
import NotifyMe from '@/components/shop/NotifyMe';
import HookahReadySetsBlock, { type HookahReadySet } from '@/components/shop/HookahReadySetsBlock';
import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import Link from 'next/link';
import Breadcrumb from '@/components/sections/Breadcrumb';
import { SectionHero, InfoColumns, SubsectionGrid, ProductsBlock, ProjectsBlock, ConsultBand } from '@/components/sections/SectionBlocks';
import SectionIcon from '@/components/sections/SectionIcon';
import { fetchJson, fetchSection, fetchSite } from '@/lib/server-catalog';
import { BUILDER_HREF, consultCopy, consultHref, sectionImage, visibleSubs, type Section } from '@/lib/sections';
import { storefrontName } from '@/lib/display';
import { FEATURES } from '@/lib/features';
import '@/styles/sections.css';
import TasteCategoryBanner from '@/components/taste/TasteCategoryBanner';
import type { TastePlacements } from '@/lib/tastePlacements';

export const dynamic = 'force-dynamic';

export async function generateMetadata(props: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const s = await fetchSection<Section>(params.slug);
  if (!s) return { title: 'بخش پیدا نشد', robots: { index: false } };
  return { title: storefrontName(s.name_fa), description: s.tagline_fa || s.description_fa, alternates: { canonical: `/category/${s.slug}` }, openGraph: { title: storefrontName(s.name_fa), description: s.tagline_fa || s.description_fa || undefined, url: `/category/${s.slug}` } };
}

export default async function SectionPage(props: { params: Promise<{ slug: string }> }) {
  const params = await props.params;
  const cookieStore = await cookies();
  const channel = FEATURES.wholesale && cookieStore.get('buy_mode')?.value === 'wholesale' ? 'wholesale' : 'retail';
  const s = await fetchSection<Section>(params.slug, channel);
  if (!s) notFound();
  const site = FEATURES.tasteTest ? await fetchSite<{ site?: { taste_placements?: TastePlacements } }>() : null;
  const subs = visibleSubs(s.subcategories);
  const builderSub = FEATURES.smartPlanner ? subs.find((x) => x.show_builder) : undefined;
  const copy = consultCopy(s.consult_type);
  const cHref = consultHref(s.consult_type, s.slug);
  const actions = [
    ...(builderSub ? [{ label: 'طراحی خانهٔ هوشمند من', href: `/category/${s.slug}/${builderSub.slug}#builder` }] : []),
    ...(FEATURES.smartPlanner ? [] : [{ label: 'مشاهدهٔ کالاها و فیلترها', href: `/shop?category_slug=${s.slug}` }]),
    { label: copy.label, href: cHref, variant: 'ghost' as const },
  ];
  const products = s.products || [];
  const hookahReadySets = FEATURES.hookahReadySets && s.slug === 'hookah'
    ? await fetchJson<HookahReadySet[]>('/hookah-ready-sets', 60).then((value) => value || [])
    : [];

  return (
    <div className="stack sec-page">
      <Breadcrumb items={[FEATURES.projects ? { label: 'محصولات و راهکارها', href: '/solutions' } : { label: 'فروشگاه', href: '/shop' }, { label: storefrontName(s.name_fa) }]} />
      <TasteCategoryBanner categorySlug={s.slug} placements={site?.site?.taste_placements} />
      <SectionHero
        eyebrow={`${BRAND.name}`}
        icon={s.icon}
        title={s.name_fa}
        tagline={s.tagline_fa}
        body={s.description_fa}
        image={sectionImage(s.slug, s.image_path)}
        actions={actions}
      />

      {s.has_subsections && <SubsectionGrid parentSlug={s.slug} subs={subs} heading={`زیربخش‌های ${storefrontName(s.name_fa)}`} />}

      {builderSub && (
        <section className="builder-promo card" aria-labelledby="bp-h">
          <span className="builder-promo-icon" aria-hidden="true"><SectionIcon name="home" size={28} /></span>
          <div className="stack" style={{ gap: '0.25rem', flex: 1 }}>
            <h2 id="bp-h" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>خانهٔ هوشمند من</h2>
            <p className="muted" style={{ margin: 0 }}>با چند سؤال کوتاه، سه پکیج اقتصادی، استاندارد و حرفه‌ای از محصولات موجود بگیرید.</p>
          </div>
          <Link href={BUILDER_HREF} className="btn">شروع طراحی</Link>
        </section>
      )}

      <InfoColumns applications={s.applications} benefits={s.benefits} />

      {FEATURES.hookahReadySets && s.slug === 'hookah' && <HookahReadySetsBlock sets={hookahReadySets} />}

      <ProductsBlock channel={channel}
        products={products}
        title={s.has_subsections ? 'کالاهای این بخش' : `انواع ${storefrontName(s.name_fa)}`}
        moreHref={`/shop?category_slug=${s.slug}`}
        consultHref={cHref}
      />

      {channel === 'retail' && products.length === 0 && <NotifyMe categoryId={s.id} />}

      {FEATURES.projects && <ProjectsBlock projects={s.projects || []} moreHref={`/projects?section=${s.slug}`} />}

      <ConsultBand title={copy.title} body={copy.body} href={cHref} label={copy.label} />
    </div>
  );
}
