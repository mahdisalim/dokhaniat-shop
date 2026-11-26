import { BRAND } from '@/lib/brand';
import { contactEntries, type SiteContact } from '@/lib/contact';

type Site = {
  name?: string;
  logo?: string;
  contact?: SiteContact;
};

export default function OrganizationJsonLd({ site, baseUrl }: { site?: Site | null; baseUrl: string }) {
  if (!site) return null;
  const phones = contactEntries(site.contact?.phones, site.contact?.phone).map((p) => p.value);
  const emails = contactEntries(site.contact?.emails, site.contact?.email).map((e) => e.value);
  const addresses = contactEntries(site.contact?.addresses, site.contact?.address);
  const ld: Record<string, unknown> = {
    '@context': 'https://schema.org',
    '@type': 'Organization',
    name: site.name || `${BRAND.name}`,
    url: baseUrl,
  };
  if (site.logo) ld.logo = site.logo.startsWith('http') ? site.logo : new URL(site.logo, baseUrl).toString();
  if (phones.length === 1) ld.telephone = phones[0];
  else if (phones.length > 1) ld.telephone = phones;
  if (emails.length === 1) ld.email = emails[0];
  else if (emails.length > 1) ld.email = emails;
  if (addresses.length === 1) {
    ld.address = {
      '@type': 'PostalAddress',
      streetAddress: addresses[0].value,
      addressCountry: 'IR',
      ...(addresses[0].label ? { name: addresses[0].label } : {}),
    };
  } else if (addresses.length > 1) {
    ld.address = addresses.map((a) => ({
      '@type': 'PostalAddress',
      streetAddress: a.value,
      addressCountry: 'IR',
      ...(a.label ? { name: a.label } : {}),
    }));
  }
  return (
    <script
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: JSON.stringify(ld).replace(/</g, '\\u003c') }}
    />
  );
}
