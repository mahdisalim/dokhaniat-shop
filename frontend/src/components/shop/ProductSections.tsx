import Link from 'next/link';
import { productHref } from '@/lib/productHref';
import { storefrontName } from '@/lib/display';
import type { ArticleCard, MiniProduct, ProductContent } from '@/lib/plan';
import ConsultCta from './ConsultCta';

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="card stack product-section">
      <h2 style={{ margin: 0, fontSize: 'var(--text-lg)' }}>{title}</h2>
      {children}
    </section>
  );
}

function Bullets({ items }: { items: string[] }) {
  return <ul className="product-section-list">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>;
}

/** «نیازمندی‌ها»: the only place relay / RSIP appear outside control-modules (besides builder + one-line mention). */
export function RequiresBlock({ items }: { items: MiniProduct[] }) {
  if (!items?.length) return null;
  return (
    <Section title="برای کارکرد این محصول لازم است">
      <ul className="requires-list">
        {items.map((r) => (
          <li key={r.id} className="row requires-item">
            {r.image_path && <img src={r.image_path} alt="" width={48} height={48} loading="lazy" />}
            <div className="stack" style={{ gap: 2, minWidth: 0 }}>
              <Link href={productHref(r)}>{storefrontName(r.name_fa)}</Link>
              {r.note_fa && <span className="muted" style={{ fontSize: 'var(--text-sm)' }}>{r.note_fa}</span>}
            </div>
          </li>
        ))}
      </ul>
    </Section>
  );
}

/** Admin-managed product page sections; each one is hidden when empty (no gaps, no placeholders). */
export default function ProductSections({
  content, requires = [], articles = [], showConsult = true, videoSlot, isFullHookah = false, showHookahBoxContents = false,
}: { content?: ProductContent | null; requires?: MiniProduct[]; articles?: ArticleCard[]; showConsult?: boolean; videoSlot?:React.ReactNode; isFullHookah?: boolean; showHookahBoxContents?: boolean }) {
  const c = content || {};
  const showBox = !isFullHookah || showHookahBoxContents;
  return (
    <>
      {c.overview && <Section title="نمای کلی"><p style={{ margin: 0, whiteSpace: 'pre-line' }}>{c.overview}</p></Section>}
      {!!c.features?.length && <Section title="ویژگی‌ها"><Bullets items={c.features} /></Section>}
      {!!c.use_cases?.length && <Section title="کاربردها"><Bullets items={c.use_cases} /></Section>}
      <RequiresBlock items={requires} />
      {c.compatibility && <Section title="سازگاری"><p style={{ margin: 0, whiteSpace: 'pre-line' }}>{c.compatibility}</p></Section>}
      {showBox && !!c.in_box?.length && <Section title={isFullHookah ? 'محتویات جعبه' : 'اقلام داخل جعبه'}><Bullets items={c.in_box} /></Section>}
      {!!c.downloads?.length && (
        <Section title="دانلودها">
          <ul className="product-section-list">
            {c.downloads.map((d, i) => (
              <li key={i}><a href={d.url} target={d.url.startsWith('/') ? undefined : '_blank'} rel="noopener noreferrer">{d.label}</a></li>
            ))}
          </ul>
        </Section>
      )}
      {!!c.faq?.length && (
        <Section title="پرسش‌های متداول">
          {c.faq.map((f, i) => (
            <details key={i} className="faq-item">
              <summary>{f.q}</summary>
              <p className="muted" style={{ margin: '0.75rem 0 0', whiteSpace: 'pre-line' }}>{f.a}</p>
            </details>
          ))}
        </Section>
      )}
      {videoSlot}
      {!!articles?.length && (
        <Section title="مقاله‌های مرتبط">
          <ul className="product-section-list">
            {articles.map((a) => <li key={a.slug}><Link href={`/guides/${a.slug}`}>{a.title_fa}</Link></li>)}
          </ul>
        </Section>
      )}
      {showConsult && <ConsultCta />}
    </>
  );
}
