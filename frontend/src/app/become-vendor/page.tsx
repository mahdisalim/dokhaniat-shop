import type { Metadata } from 'next';
import Link from 'next/link';
import SectionIcon from '@/components/sections/SectionIcon';
import { fetchSite } from '@/lib/server-catalog';
import { FEATURES } from '@/lib/features';

type VendorPage = {
  title?: string; lead?: string; image?: string; note?: string; cta_label?: string; cta_href?: string;
  benefits?: { title: string; body?: string; icon?: string }[]; steps?: string[];
};

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: 'همکاری با ما؛ فروشنده شوید', alternates: { canonical: '/become-vendor' } };

/** Phase 0.5 placeholder for vendor onboarding: explanation + lead form (consult flow, type vendor_lead).
 *  The full vendor signup / panel is Phase 1. Copy comes from site.vendor_page in the content pack. */
export default async function BecomeVendorPage() {
  const data = await fetchSite<{ site?: { vendor_page?: VendorPage; contact?: { email?: string; phone?: string } } }>();
  const v = data?.site?.vendor_page || {};
  const href = FEATURES.consult ? (v.cta_href || '/consult?type=vendor_lead') : '/support#contact';
  return (
    <div className="stack mk-home">
      <section className="mk-vendor mk-vendor-page" style={v.image ? { ['--mk-vendor-img' as string]: `url(${v.image})` } : undefined}>
        <div className="mk-vendor-copy">
          <h1>{v.title || 'همکاری با ما'}</h1>
          {v.lead && <p>{v.lead}</p>}
          <Link href={href} className="btn lg mk-gold">{v.cta_label || 'ثبت درخواست همکاری'}</Link>
        </div>
      </section>
      {!!v.benefits?.length && (
        <section className="mk-section mk-why">
          <h2 className="mk-title">چرا در این بازارچه بفروشید؟</h2>
          <div className="mk-why-grid">
            {v.benefits.map((b) => (
              <div key={b.title} className="mk-why-item">
                <span className="mk-why-icon" aria-hidden><SectionIcon name={b.icon} size={26} /></span>
                <strong>{b.title}</strong>
                {b.body && <p>{b.body}</p>}
              </div>
            ))}
          </div>
        </section>
      )}
      {!!v.steps?.length && (
        <section className="mk-section card mk-steps">
          <h2 className="mk-title">مراحل همکاری</h2>
          <ol>{v.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          {v.note && <p className="muted" style={{ margin: 0 }}>{v.note}</p>}
          <div className="row">
            <Link href={href} className="btn mk-gold">{v.cta_label || 'ثبت درخواست همکاری'}</Link>
            <Link href="/faq" className="btn secondary">سوالات متداول</Link>
          </div>
        </section>
      )}
    </div>
  );
}
