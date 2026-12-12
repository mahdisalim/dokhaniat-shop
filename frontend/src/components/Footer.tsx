'use client';
import { BRAND } from '@/lib/brand';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { type ReactNode, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { t } from '@/lib/i18n';
import { logoutNow } from '@/lib/account';
import { useAuth } from '@/lib/useAuth';
import SectionIcon from '@/components/sections/SectionIcon';
import { contactEntries, mailtoHref, telHref, type SiteContact } from '@/lib/contact';

type FooterCol = { title: string; links: { label: string; href: string }[] };
type Badge = { enabled?: boolean; title: string; body?: string; icon?: string };
export type FooterSite = {
  name: string; logo: string; tagline?: string;
  footer?: { columns?: FooterCol[]; copyright?: string };
  contact?: SiteContact;
  about_short?: string;
  age_notice?: string;
  social?: { label: string; href: string }[];
  newsletter?: { enabled?: boolean; title?: string; body?: string; placeholder?: string; button?: string };
  trust_badges?: Badge[];
};
type Site = FooterSite;

function isAccountColumn(c: FooterCol): boolean {
  if ((c.title || '').trim() === 'حساب') return true;
  // Only a column made purely of login / account links is the account column (a «خدمات مشتریان»
  // column that also links /account/orders stays a normal link column).
  return (c.links || []).length > 0 && (c.links || []).every((l) => {
    const h = (l.href || '').split('?')[0].split('#')[0];
    return h === '/login' || h === '/register' || h === '/login-required' || h.startsWith('/account');
  });
}

function FooterIcon({ name }: { name: 'phone' | 'mail' | 'clock' }) {
  const common = {
    viewBox: '0 0 24 24',
    width: 16,
    height: 16,
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.8,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
    className: 'footer-contact-icon',
  };
  if (name === 'phone') {
    return (
      <svg {...common}>
        <path d="M2.7 5.2c0-.7.5-1.3 1.2-1.4l2.6-.4c.6-.1 1.2.3 1.4.9l1 2.6c.2.5 0 1.1-.4 1.4L7.3 9.4a12.5 12.5 0 0 0 7.3 7.3l1.1-1.2c.3-.4.9-.6 1.4-.4l2.6 1c.6.2 1 0.8.9 1.4l-.4 2.6c-.1.7-.7 1.2-1.4 1.2C10.8 21.9 2.1 13.2 2.7 5.2z" />
      </svg>
    );
  }
  if (name === 'mail') {
    return (
      <svg {...common}>
        <rect x="3" y="5" width="18" height="14" rx="2" />
        <path d="M3 7.5 12 13l9-5.5" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3.2 2" />
    </svg>
  );
}

function FooterColumn({ title, children }: { title: string; children: ReactNode }) {
  const [desktop, setDesktop] = useState(true);
  useEffect(() => {
    const media = window.matchMedia('(min-width: 601px)');
    const sync = () => setDesktop(media.matches);
    sync();
    media.addEventListener('change', sync);
    return () => media.removeEventListener('change', sync);
  }, []);
  return <details className="footer-col footer-disclosure" open={desktop}>
    <summary className="ft-col-title" tabIndex={desktop ? -1 : undefined}>{title}</summary>
    <div className="stack footer-col-links">{children}</div>
  </details>;
}

function FooterContactColumn({ contact }: { contact?: SiteContact }) {
  const phones = contactEntries(contact?.phones, contact?.phone);
  const emails = contactEntries(contact?.emails, contact?.email);
  const hours = (contact?.hours || '').trim();
  if (!phones.length && !emails.length && !hours) return null;
  return (
    <FooterColumn title="ارتباط با ما">
      {phones.map((p, i) => (
        <Link key={`p-${i}-${p.value}`} href={telHref(p.value)} className="footer-contact-item">
          <FooterIcon name="phone" />
          {p.label ? <span className="footer-contact-label">{p.label}</span> : null}
          <span className="footer-contact-value" dir="ltr">{p.value}</span>
        </Link>
      ))}
      {emails.map((e, i) => (
        <Link key={`e-${i}-${e.value}`} href={mailtoHref(e.value)} className="footer-contact-item">
          <FooterIcon name="mail" />
          {e.label ? <span className="footer-contact-label">{e.label}</span> : null}
          <span className="footer-contact-value" dir="ltr">{e.value}</span>
        </Link>
      ))}
      {hours ? (
        <div className="footer-contact-item footer-contact-hours">
          <FooterIcon name="clock" />
          <span>{hours}</span>
        </div>
      ) : null}
    </FooterColumn>
  );
}

function FooterAccountColumn({ title }: { title: string }) {
  const auth = useAuth();
  const router = useRouter();
  const [ready, setReady] = useState(false);
  useEffect(() => { setReady(true); }, []);

  const loggedIn = ready && !!auth;
  const items = !ready
    ? []
    : loggedIn
      ? [
          { label: 'حساب من', href: '/account' },
          { label: 'سفارش‌ها', href: '/account/orders' },
          { label: 'تیکت‌ها', href: '/account/support' },
        ]
      : [
          { label: 'ورود یا ثبت‌نام', href: '/login' },
        ];

  return (
    <FooterColumn title={title || 'حساب'}>
      {/* Reserve logged-in height so «ورود» does not flash, then jump, after hydration. */}
      <div className="footer-account-links" style={{ visibility: ready ? 'visible' : 'hidden', minHeight: '6rem' }}>
        {items.map((l) => <Link key={l.href + l.label} href={l.href}>{l.label}</Link>)}
        {loggedIn && (
          <button
            type="button"
            className="footer-link-btn"
            onClick={() => { logoutNow(); router.push('/'); }}
          >
            {t.nav.logout}
          </button>
        )}
      </div>
    </FooterColumn>
  );
}

/** CMS columns, minus a stale «ارتباط با ما», with the dynamic contact column after حساب. */
function orderedColumns(cols: FooterCol[]): Array<{ kind: 'cms' | 'account' | 'contact'; col?: FooterCol }> {
  const cleaned = cols.filter((c) => (c.title || '').trim() !== 'ارتباط با ما');
  const out: Array<{ kind: 'cms' | 'account' | 'contact'; col?: FooterCol }> = [];
  let contactPlaced = false;
  for (const c of cleaned) {
    if (isAccountColumn(c)) {
      out.push({ kind: 'account', col: c });
      if (!contactPlaced) out.push({ kind: 'contact' });
      contactPlaced = true;
    } else {
      out.push({ kind: 'cms', col: c });
    }
  }
  if (!contactPlaced) out.push({ kind: 'contact' });
  return out;
}

/** Make sure the blog (/guides) is linked once, in the «فروشگاه» column (or the first link column). */
function withBlogLink<T extends { kind: string; col?: FooterCol }>(cols: T[]): T[] {
  const linkCols = cols.filter((c) => c.kind !== 'account' && c.kind !== 'contact' && c.col);
  if (!linkCols.length || linkCols.some((c) => c.col!.links.some((l) => l.href.startsWith('/guides')))) return cols;
  const target = linkCols.find((c) => c.col!.title.includes('فروشگاه')) || linkCols.find((c) => c.col!.links.some((l) => l.href === '/faq')) || linkCols[0];
  return cols.map((c) => (c === target ? { ...c, col: { ...c.col!, links: [...c.col!.links, { label: 'بلاگ و راهنماها', href: '/guides' }] } } : c));
}

function Newsletter({ cfg }: { cfg: NonNullable<FooterSite['newsletter']> }) {
  const [error, setError] = useState('');
  return (
    <form className="ft-news" onSubmit={(e) => { e.preventDefault(); setError('ثبت‌نام در خبرنامه در حال حاضر انجام نمی‌شود.'); }}>
      <div>
        <strong>{cfg.title || 'خبرنامه'}</strong>
        {cfg.body && <p>{cfg.body}</p>}
      </div>
      <div className="ft-news-row">
        <input className="input" type="email" inputMode="email" aria-label={cfg.placeholder || 'ایمیل'} placeholder={cfg.placeholder || 'ایمیل'} required />
        <button type="submit" className="btn mk-gold">{cfg.button || 'عضویت'}</button>
      </div>
      {error && <p className="ft-news-note" role="alert">{error}</p>}
    </form>
  );
}

export default function Footer({ initialSite }: { initialSite?: Site | null }) {
  // #18: server-provided content so the footer does not grow after load.
  const [site, setSite] = useState<Site | null>(initialSite || null);
  useEffect(() => {
    if (initialSite) return;
    api<{ site: Site }>('/catalog/site', { auth: false }).then((d) => setSite(d.site)).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const cols = withBlogLink(orderedColumns(site?.footer?.columns || []));
  const tagline = (site?.tagline || t.tagline || '').trim();
  const badges = (site?.trust_badges || []).filter((b) => b?.enabled === true && b.title);
  const social = (site?.social || []).filter((x) => x && x.href);
  return (
    <footer className="site-footer ft">
      <div className="container stack" style={{ gap: '2rem' }}>
        {(site?.newsletter?.enabled === true || badges.length > 0) && (
          <div className="ft-top">
            {site?.newsletter?.enabled === true && <Newsletter cfg={site.newsletter} />}
            {badges.length > 0 && (
              <ul className="ft-badges" aria-label="نمادها و ضمانت‌ها">
                {badges.map((b) => (
                  <li key={b.title}>
                    <span className="ft-badge-icon" aria-hidden><SectionIcon name={b.icon} size={22} /></span>
                    <span><strong>{b.title}</strong>{b.body && <small>{b.body}</small>}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <div className="ft-main">
          <div className="ft-brand stack" style={{ gap: '0.75rem' }}>
            <Link href="/" className="brand footer-brand">
              <img src={site?.logo || BRAND.logo} alt={`لوگوی ${BRAND.name}`} width={44} height={44} />
              <span className="footer-brand-text">
                <span className="footer-brand-name">{site?.name || t.brand}</span>
                {tagline ? <span className="footer-tagline">{tagline}</span> : null}
              </span>
            </Link>
            {site?.about_short && <p className="ft-about">{site.about_short}</p>}
            {social.length > 0 && (
              <div className="ft-social">
                {social.map((x) => <a key={x.href} href={x.href} target="_blank" rel="noopener noreferrer">{x.label}</a>)}
              </div>
            )}
          </div>
          {!!cols.length && (
            <div className="footer-grid">
              {cols.map((slot, i) => {
                if (slot.kind === 'account') {
                  return <FooterAccountColumn key={`account:${slot.col?.title || i}`} title={slot.col?.title || 'حساب'} />;
                }
                if (slot.kind === 'contact') {
                  return <FooterContactColumn key="contact" contact={site?.contact} />;
                }
                const c = slot.col!;
                return (
                  <FooterColumn key={c.title} title={c.title}>
                    {c.links.map((l) => <Link key={l.href + l.label} href={l.href}>{l.label}</Link>)}
                  </FooterColumn>
                );
              })}
            </div>
          )}
        </div>
        <div className="ft-bottom">
          {site?.age_notice && (
            <p className="ft-age"><span className="mk-age-badge" aria-hidden>۱۸+</span>{site.age_notice}</p>
          )}
          <span>{site?.footer?.copyright || `© ${t.brand}`}</span>
        </div>
      </div>
    </footer>
  );
}
