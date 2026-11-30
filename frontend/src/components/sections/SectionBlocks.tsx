import Link from 'next/link';
import ProductCard, { ProductCardData } from '@/components/ui/ProductCard';
import SectionIcon from './SectionIcon';
import EmptyArt from '@/components/ui/EmptyArt';
import { storefrontName, storefrontText, toFaDigits } from '@/lib/display';
import type { ProjectSummary } from '@/lib/sections';
import { productHref } from '@/lib/productHref';

export function SectionHero({
  eyebrow, title, tagline, body, icon, image, actions,
}: {
  eyebrow?: string; title: string; tagline?: string; body?: string; icon?: string; image: string;
  actions?: { label: string; href: string; variant?: 'primary' | 'ghost' }[];
}) {
  return (
    <section className="sec-hero" aria-labelledby="sec-title">
      <div className="sec-hero-copy">
        {eyebrow && (
          <span className="sec-eyebrow">
            <SectionIcon name={icon} size={18} />
            {eyebrow}
          </span>
        )}
        <h1 id="sec-title">{storefrontName(title)}</h1>
        {tagline && <p className="sec-tagline">{storefrontText(tagline)}</p>}
        {body && <p className="sec-body">{storefrontText(body)}</p>}
        {!!actions?.length && (
          <div className="sec-hero-actions">
            {actions.map((a, index) => (
              <Link key={a.href + a.label} href={a.href} className={`btn lg ${a.variant === 'ghost' || index > 0 ? 'ghost on-dark-ghost' : ''}`}>
                {a.label}
              </Link>
            ))}
          </div>
        )}
      </div>
      <div className="sec-hero-visual" aria-hidden="true">
        <img src={image} alt="" width={480} height={360} decoding="async" fetchPriority="high" />
      </div>
    </section>
  );
}

export function InfoColumns({ applications, benefits }: { applications: string[]; benefits: string[] }) {
  if (!applications.length && !benefits.length) return null;
  return (
    <div className="info-cols">
      {!!applications.length && (
        <section className="card info-card" aria-labelledby="apps-h">
          <h2 id="apps-h" className="info-title">کاربردها</h2>
          <ul className="info-list apps">
            {applications.map((a) => <li key={a}>{storefrontText(a)}</li>)}
          </ul>
        </section>
      )}
      {!!benefits.length && (
        <section className="card info-card" aria-labelledby="benefits-h">
          <h2 id="benefits-h" className="info-title">مزایا</h2>
          <ul className="info-list benefits">
            {benefits.map((b) => <li key={b}>{storefrontText(b)}</li>)}
          </ul>
        </section>
      )}
    </div>
  );
}

export function SubsectionGrid({
  parentSlug, subs, heading = 'زیربخش‌ها', current,
}: {
  parentSlug: string;
  subs: { slug: string; name_fa: string; tagline_fa: string; icon: string; product_count?: number; page_kind?: string }[];
  heading?: string; current?: string;
}) {
  if (!subs.length) return null;
  return (
    <section className="stack" aria-labelledby="subs-h">
      <h2 id="subs-h" className="block-title">{heading}</h2>
      <ul className="sub-grid">
        {subs.map((s, i) => (
          <li key={s.slug}>
            <Link
              href={`/category/${parentSlug}/${s.slug}`}
              className={`sub-card${current === s.slug ? ' is-current' : ''}`}
              aria-current={current === s.slug ? 'page' : undefined}
            >
              <span className="sub-num" aria-hidden="true">{toFaDigits(i + 1)}</span>
              <span className="sub-icon"><SectionIcon name={s.icon} /></span>
              <span className="sub-text">
                <strong>{storefrontName(s.name_fa)}</strong>
                <span className="muted">{storefrontText(s.tagline_fa)}</span>
              </span>
              {typeof s.product_count === 'number' && s.page_kind !== 'projects' && (
                <span className="sub-count">{s.product_count ? `${toFaDigits(s.product_count)} محصول` : 'به‌زودی'}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ProductsBlock({
  products, title = 'محصولات مرتبط', moreHref, emptyTitle, emptyBody, consultHref, channel = 'retail',
}: {
  products: ProductCardData[]; title?: string; moreHref?: string; channel?: 'retail' | 'wholesale';
  emptyTitle?: string; emptyBody?: string; consultHref: string;
}) {
  return (
    <section className="stack" aria-labelledby="prod-h">
      <div className="block-head">
        <h2 id="prod-h" className="block-title">{title}</h2>
        {moreHref && <Link href={moreHref} className="block-more">مشاهده و فیلتر در فروشگاه ←</Link>}
      </div>
      {products.length > 0 ? (
        <div className="grid grid-3 product-grid">
          {products.map((p) => <ProductCard key={p.id} p={p} channel={channel} />)}
        </div>
      ) : (
        <div className="sec-empty card" role="status">
          <EmptyArt kind="products" />
          <div className="stack" style={{ gap: '0.35rem' }}>
            <h3 className="sec-empty-title">{emptyTitle || 'کالاهای این بخش به‌زودی اضافه می‌شوند'}</h3>
            <p className="muted" style={{ margin: 0 }}>
              {emptyBody || 'فروشنده‌ها در حال افزودن کالا هستند. اگر دنبال کالای خاصی هستید، استعلام بگیرید.'}
            </p>
          </div>
          <div className="row" style={{ justifyContent: 'center' }}>
            <Link href={consultHref} className="btn">استعلام کالا</Link>
            <Link href="/#mk-cats" className="btn secondary">مشاهدهٔ دسته‌بندی‌ها</Link>
          </div>
        </div>
      )}
    </section>
  );
}

export function ProjectsBlock({
  projects, title = 'پروژه‌های مرتبط', showEmpty = false, moreHref = '/projects',
}: { projects: ProjectSummary[]; title?: string; showEmpty?: boolean; moreHref?: string }) {
  if (!projects.length && !showEmpty) return null;
  return (
    <section className="stack" aria-labelledby="proj-h">
      <div className="block-head">
        <h2 id="proj-h" className="block-title">{title}</h2>
        {projects.length > 0 && <Link href={moreHref} className="block-more">همهٔ پروژه‌ها ←</Link>}
      </div>
      {projects.length > 0 ? (
        <ul className="proj-grid">
          {projects.map((p) => (
            <li key={p.id}>
              <Link href={`/projects/${p.slug}`} className="proj-card card card-hover">
                <img src={p.cover_path || '/images/sections/industrial.svg'} alt={storefrontName(p.title_fa)} width={480} height={300} loading="lazy" />
                <div className="proj-body">
                  <strong>{storefrontName(p.title_fa)}</strong>
                  {p.city_fa && <span className="muted">{p.city_fa}</span>}
                  {p.summary_fa && <p className="muted ellipsis-2" style={{ margin: 0 }}>{storefrontText(p.summary_fa)}</p>}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="sec-empty card">
          <div className="sec-empty-icon" aria-hidden="true"><SectionIcon name="folder" size={32} /></div>
          <div className="stack" style={{ gap: '0.35rem' }}>
            <strong>هنوز پروژه‌ای در این بخش منتشر نشده است</strong>
            <p className="muted" style={{ margin: 0 }}>نمونه‌کارها و مطالعات موردی پس از انتشار در این صفحه نمایش داده می‌شوند.</p>
          </div>
        </div>
      )}
    </section>
  );
}

export function ConsultBand({
  title, body, href, label = 'درخواست مشاوره', secondary,
}: { title: string; body: string; href: string; label?: string; secondary?: { label: string; href: string } }) {
  return (
    <section className="consult-band" aria-labelledby="consult-h">
      <div>
        <h2 id="consult-h">{title}</h2>
        <p>{body}</p>
      </div>
      <div className="consult-band-actions">
        <Link href={href} className="btn lg on-dark">{label}</Link>
        {secondary && <Link href={secondary.href} className="btn lg on-dark-ghost">{secondary.label}</Link>}
      </div>
    </section>
  );
}

export type KitData = {
  id: number; slug: string; kind: 'kit' | 'room'; title_fa: string; summary_fa?: string;
  items: { id: number; sku: string; slug?: string | null; name_fa: string; image_path?: string | null; note_fa?: string; qty?: number | null }[];
  requires: { id: number; name_fa: string; slug?: string | null }[];
};

/** Admin-managed kits / per-room suggestions for a subsection (hidden when none are published). */
export function KitsBlock({ kits, consultHref }: { kits: KitData[]; consultHref: string }) {
  const list = (kits || []).filter((k) => k.items.length);
  if (!list.length) return null;
  const groups = [
    { kind: 'kit', title: 'کیت‌های پیشنهادی', items: list.filter((k) => k.kind === 'kit') },
    { kind: 'room', title: 'پیشنهاد اتاق‌به‌اتاق', items: list.filter((k) => k.kind === 'room') },
  ].filter((g) => g.items.length);
  // One-line infrastructure mention (relay / RSIP live only under control-modules).
  const infra = Array.from(new Map(list.flatMap((k) => k.requires).map((r) => [r.id, r])).values());
  return (
    <>
      {groups.map((g) => (
        <section key={g.kind} className="stack" aria-labelledby={`kits-${g.kind}`}>
          <h2 id={`kits-${g.kind}`} className="block-title">{g.title}</h2>
          <ul className="kit-grid">
            {g.items.map((k) => (
              <li key={k.id} className="card stack kit-card">
                <strong>{storefrontName(k.title_fa)}</strong>
                {k.summary_fa && <p className="muted" style={{ margin: 0 }}>{storefrontText(k.summary_fa)}</p>}
                <ul className="kit-items">
                  {k.items.map((it) => (
                    <li key={`${k.id}-${it.id}`}>
                      <Link href={productHref(it)}>{storefrontName(it.name_fa)}</Link>
                      {it.qty ? <span className="muted"> × {toFaDigits(it.qty)}</span> : null}
                      {it.note_fa && <span className="muted"> — {it.note_fa}</span>}
                    </li>
                  ))}
                </ul>
                <div className="row"><Link href={consultHref} className="btn sm secondary">استعلام این ترکیب</Link></div>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {infra.length > 0 && (
        <p className="muted infra-line">
          بعضی از این کالاها به کالای مکمل نیاز دارند:{' '}
          {infra.map((r, i) => (
            <span key={r.id}>{i ? '، ' : ''}<Link href={productHref(r)}>{storefrontName(r.name_fa)}</Link></span>
          ))}
          {' '}— در صورت نیاز استعلام بگیرید.
        </p>
      )}
    </>
  );
}
