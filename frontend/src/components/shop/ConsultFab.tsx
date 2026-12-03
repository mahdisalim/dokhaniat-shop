'use client';
import { useEffect, useState } from 'react';
import { usePathname } from 'next/navigation';
import { api } from '@/lib/api';
import { useAuth } from '@/lib/useAuth';
import { loginRequiredPath } from '@/lib/loginRequired';
import { contactEntries, type SiteContact } from '@/lib/contact';

type Contact = SiteContact;

function normalizePhone(raw: string) {
  return raw.replace(/[^\d+]/g, '').replace(/^۰|^٠/, '');
}

function faToAsciiDigits(s: string) {
  return s.replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)));
}

export default function ConsultFab() {
  const [href, setHref] = useState<string | null>(null);
  const [label, setLabel] = useState('مشاوره');
  const pathname = usePathname();
  const auth = useAuth();

  useEffect(() => {
    api<{ site?: { contact?: Contact } }>('/catalog/site', { auth: false })
      .then((d) => {
        const c = d?.site?.contact || {};
        const url = (c.consult_url || '').trim();
        const wa = (c.whatsapp || '').trim();
        const phone = contactEntries(c.phones, c.phone)[0]?.value || '';
        if (c.consult_label) setLabel(c.consult_label);
        if (url) { setHref(url); return; }
        if (wa) {
          const n = faToAsciiDigits(wa).replace(/[^\d]/g, '');
          if (n) { setHref(`https://wa.me/${n}`); return; }
        }
        if (phone) {
          const n = faToAsciiDigits(phone).replace(/[^\d+]/g, '');
          if (n) { setHref(`tel:${n}`); return; }
        }
        setHref(null);
      })
      .catch(() => setHref(null));
  }, []);

  // #34: product, cart and checkout have their own CTAs; the FAB would cover them on mobile.
  const hideOn = ['/consult', '/product/', '/cart', '/checkout', '/payment'];
  if (!href || hideOn.some((p) => pathname?.startsWith(p))) return null;

  const isSiteConsult = href.startsWith('/') && !href.startsWith('//');
  const hasInlineLogin = /^\/consult(?:[/?#]|$)/.test(href);
  const go = (!auth && isSiteConsult && !hasInlineLogin) ? loginRequiredPath(href, 'consult') : href;

  return (
    <a
      className="consult-fab"
      href={go}
      target={go.startsWith('http') ? '_blank' : undefined}
      rel={go.startsWith('http') ? 'noopener noreferrer' : undefined}
      aria-label={label}
    >
      <span className="consult-fab-icon" aria-hidden>💬</span>
      <span className="consult-fab-label">{label}</span>
    </a>
  );
}
