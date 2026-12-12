import Link from 'next/link';
import { fetchSite } from '@/lib/server-catalog';
import { t } from '@/lib/i18n';
import SupportHashRedirect from './SupportHashRedirect';
import ContactDetails from '@/components/ContactDetails';
import type { SiteContact } from '@/lib/contact';

type SupportPage = { slug: string; title: string; body: string; links?: { label: string; href: string }[] };
type Site = {
  support?: { pages?: SupportPage[] };
  site?: { contact?: SiteContact };
};

// #18: rendered on the server so the contact card does not jump in after load.
export default async function SupportPage() {
  const site = await fetchSite<Site>();

  const pages = (site?.support?.pages || []).filter((p) => !['guides', 'downloads', 'guide', 'download'].includes(p.slug));
  const contact = site?.site?.contact;

  return (
    <div className="stack fade-up">
      <SupportHashRedirect />
      <h1 style={{ margin: 0 }}>{t.support.title}</h1>
      <p className="muted" style={{ margin: 0 }}>
        برای پرسش‌های رایج به <Link className="touch-target-link" href="/faq">{t.support.faq}</Link> سر بزنید؛ برای تماس مستقیم از راه‌های زیر استفاده کنید.
      </p>
      <Link className="btn" href="/faq">{t.support.see_faq}</Link>
      {pages.map((p) => (
        <section key={p.slug} id={p.slug} className="card stack">
          <h2 style={{ margin: 0 }}>{p.title}</h2>
          <p className="muted" style={{ margin: 0 }}>{p.body}</p>
          <div className="row">
            {(p.links || []).map((l) => (
              <a key={l.href + l.label} className="btn secondary" href={l.href}>{l.label}</a>
            ))}
          </div>
        </section>
      ))}
      <div className="card stack" id="contact">
        <h2 style={{ margin: 0 }}>{t.support.contact}</h2>
        {contact && (contact.phone || contact.email || contact.address || contact.phones?.length || contact.emails?.length || contact.addresses?.length) ? (
          <ContactDetails contact={contact} />
        ) : (
          <p className="muted" style={{ margin: 0 }}>{t.support.contact_body}</p>
        )}
        <Link className="btn secondary" href="/consult">استعلام کالا</Link>
        <p className="muted" style={{ margin: 0 }}>برای پیگیری یک موضوع مشخص می‌توانید تیکت ثبت کنید.</p>
        <Link className="btn" href="/support/tickets/new">ثبت تیکت</Link>
      </div>
    </div>
  );
}
