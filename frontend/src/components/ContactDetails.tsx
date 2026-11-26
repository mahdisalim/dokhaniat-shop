import { contactEntries, mailtoHref, telHref, type SiteContact } from '@/lib/contact';

export default function ContactDetails({
  contact,
  showAddresses = true,
  showHours = true,
  kindLabels = true,
  className,
}: {
  contact: SiteContact;
  showAddresses?: boolean;
  showHours?: boolean;
  /** When false, only an explicit entry label is shown (footer). */
  kindLabels?: boolean;
  className?: string;
}) {
  const phones = contactEntries(contact.phones, contact.phone);
  const emails = contactEntries(contact.emails, contact.email);
  const addresses = showAddresses ? contactEntries(contact.addresses, contact.address) : [];
  if (!phones.length && !emails.length && !addresses.length && !(showHours && contact.hours)) return null;

  function prefix(label: string | undefined, kind: string) {
    if (label) return `${label}: `;
    if (kindLabels) return `${kind}: `;
    return '';
  }

  return (
    <div className={className}>
      {phones.map((p, i) => (
        <div key={`p-${i}-${p.value}`}>
          {prefix(p.label, 'تلفن')}
          <a href={telHref(p.value)} dir="ltr">{p.value}</a>
        </div>
      ))}
      {emails.map((e, i) => (
        <div key={`e-${i}-${e.value}`}>
          {prefix(e.label, 'ایمیل')}
          <a href={mailtoHref(e.value)} dir="ltr">{e.value}</a>
        </div>
      ))}
      {addresses.map((a, i) => (
        <div key={`a-${i}-${a.value}`}>
          {prefix(a.label, 'آدرس')}
          <span>{a.value}</span>
        </div>
      ))}
      {showHours && contact.hours ? <div>{contact.hours}</div> : null}
    </div>
  );
}
