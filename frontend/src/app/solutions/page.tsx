import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import Link from 'next/link';
import Breadcrumb from '@/components/sections/Breadcrumb';
import SectionIcon from '@/components/sections/SectionIcon';
import { fetchSections } from '@/lib/server-catalog';
import { BUILDER_HREF, sectionImage, visibleSubs, type Section } from '@/lib/sections';
import { storefrontName, storefrontText } from '@/lib/display';
import '@/styles/sections.css';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = {
  title: 'محصولات و راهکارها',
  description: `ساختمان هوشمند، دستگیره هوشمند، هوشمندسازی صنعتی و نیروگاه خورشیدی ${BRAND.name}.`,
};

export default async function SolutionsPage() {
  const sections = (await fetchSections<Section[]>()) || [];
  return (
    <div className="stack sec-page">
      <Breadcrumb items={[{ label: 'محصولات و راهکارها' }]} />
      <header className="stack" style={{ gap: '0.35rem' }}>
        <h1 style={{ margin: 0 }}>محصولات و راهکارها</h1>
        <p className="muted" style={{ margin: 0 }}>حوزهٔ مورد نظرتان را انتخاب کنید؛ هر بخش معرفی، محصولات مرتبط و فرم مشاورهٔ اختصاصی دارد.</p>
      </header>
      {!sections.length && <p className="muted">فهرست بخش‌ها در دسترس نیست. کمی بعد دوباره تلاش کنید.</p>}
      <div className="solutions-list">
        {sections.map((s) => {
          const subs = visibleSubs(s.subcategories);
          return (
            <section key={s.slug} className="card solution-card" aria-labelledby={`sol-${s.slug}`}>
              <Link href={`/category/${s.slug}`} className="solution-head">
                <img src={sectionImage(s.slug, s.image_path)} alt={storefrontName(s.name_fa)} width={160} height={120} loading="lazy" />
                <span className="stack" style={{ gap: '0.25rem' }}>
                  <span className="pillar-icon" aria-hidden="true"><SectionIcon name={s.icon} /></span>
                  <h2 id={`sol-${s.slug}`} style={{ margin: 0 }}>{storefrontName(s.name_fa)}</h2>
                  <span className="muted">{storefrontText(s.tagline_fa)}</span>
                </span>
              </Link>
              {subs.length > 0 ? (
                <ul className="solution-subs">
                  {subs.map((x) => (
                    <li key={x.slug}>
                      <Link href={`/category/${s.slug}/${x.slug}`}>
                        <SectionIcon name={x.icon} size={18} />
                        <span>{storefrontName(x.name_fa)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <Link href={`/category/${s.slug}`} className="btn secondary">مشاهدهٔ انواع {storefrontName(s.name_fa)}</Link>
              )}
            </section>
          );
        })}
      </div>
      <Link href={BUILDER_HREF} className="builder-promo card" style={{ textDecoration: 'none' }}>
        <span className="builder-promo-icon" aria-hidden="true"><SectionIcon name="home" size={28} /></span>
        <span className="stack" style={{ gap: '0.2rem', flex: 1 }}>
          <strong>خانهٔ هوشمند من</strong>
          <span className="muted">پکیج پیشنهادی خانه‌تان را در چند دقیقه طراحی کنید.</span>
        </span>
        <span className="btn" aria-hidden="true">شروع</span>
      </Link>
    </div>
  );
}
