'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { t } from '@/lib/i18n';
import { contactEntries, mailtoHref, telHref, type SiteContact } from '@/lib/contact';

type FooterCol = { title: string; links: { label: string; href: string }[] };
type Site = {
  name: string; logo: string;
  footer?: { columns?: FooterCol[]; copyright?: string };
  contact?: SiteContact;
};

export default function Footer() {
  const [site, setSite] = useState<Site | null>(null);
  useEffect(() => {
    api<{ site: Site }>('/catalog/site', { auth: false }).then((d) => setSite(d.site)).catch(() => {});
  }, []);
  const cols = site?.footer?.columns || [];
  return (
    <footer className="site-footer">
      <div className="container stack" style={{ gap: '2rem' }}>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <div className="brand">
            <img src={site?.logo || '/images/logo.png?v=2'} alt="" width={36} height={36} />
            <span>{site?.name || t.brand}</span>
          </div>
          {site?.contact && (
            <div className="muted" style={{ fontSize: 'var(--text-sm)' }}>
              {contactEntries(site.contact.phones, site.contact.phone).map((p, i) => (
                <div key={`p-${i}`}>{p.label ? `${p.label}: ` : null}<a href={telHref(p.value)} dir="ltr">{p.value}</a></div>
              ))}
              {contactEntries(site.contact.emails, site.contact.email).map((e, i) => (
                <div key={`e-${i}`}>{e.label ? `${e.label}: ` : null}<a href={mailtoHref(e.value)} dir="ltr">{e.value}</a></div>
              ))}
            </div>
          )}
        </div>
        {!!cols.length && (
          <div className="footer-grid">
            {cols.map((c) => (
              <div key={c.title} className="stack" style={{ gap: '0.5rem' }}>
                <strong style={{ color: 'white' }}>{c.title}</strong>
                {c.links.map((l) => <Link key={l.href + l.label} href={l.href}>{l.label}</Link>)}
              </div>
            ))}
          </div>
        )}
        <div style={{ borderTop: '1px solid rgba(255,255,255,.08)', paddingTop: '1rem', fontSize: 'var(--text-sm)' }}>
          {site?.footer?.copyright || `© ${t.brand}`}
        </div>
      </div>
    </footer>
  );
}
