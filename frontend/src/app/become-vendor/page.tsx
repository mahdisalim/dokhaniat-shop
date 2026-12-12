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

/** Vendor onboarding landing. The CTA opens the vendor panel signup (Phase 1) when
 *  NEXT_PUBLIC_VENDOR_PANEL_URL is set, else the lead form. Copy comes from site.vendor_page. */
export default async function BecomeVendorPage() {
  const data = await fetchSite<{ site?: { vendor_page?: VendorPage; contact?: { email?: string; phone?: string } } }>();
  const v = data?.site?.vendor_page || {};
  // Phase 1: the vendor panel (separate app, NEXT_PUBLIC_VENDOR_PANEL_URL) owns signup; the lead form is the fallback.
  const panel = (process.env.NEXT_PUBLIC_VENDOR_PANEL_URL || '').replace(/\/$/, '');
  const href = panel ? `${panel}/signup` : FEATURES.consult ? (v.cta_href || '/consult?type=vendor_lead') : '/support#contact';
  const cta = panel ? 'ثبت‌نام در پنل فروشندگان' : (v.cta_label || 'ثبت درخواست همکاری');
  return (
    <div className="stack mk-home">
      <section className="mk-vendor mk-vendor-page" style={v.image ? { ['--mk-vendor-img' as string]: `url(${v.image})` } : undefined}>
        <div className="mk-vendor-copy">
          <h1>{v.title || 'همکاری با ما'}</h1>
          {v.lead && <p>{v.lead}</p>}
          <a href={href} className="btn lg mk-gold">{cta}</a>
          {panel && <p style={{ marginTop: 12 }}>قبلاً ثبت‌نام کرده‌اید؟ <a className="touch-target-link" href={`${panel}/login`} style={{ textDecoration: 'underline' }}>ورود به پنل فروشندگان</a></p>}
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
            <a href={href} className="btn mk-gold">{cta}</a>
            <Link href="/faq" className="btn secondary">سوالات متداول</Link>
          </div>
        </section>
      )}
    </div>
  );
}
