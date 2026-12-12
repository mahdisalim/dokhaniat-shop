import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import Link from 'next/link';
import { fetchSite } from '@/lib/server-catalog';
import { t } from '@/lib/i18n';
import { DEFAULT_FAQ, FaqContent, FaqGroup } from '@/content/faq';

type Site = { faq?: FaqContent | { q: string; a: string }[]; support?: { faq?: { q: string; a: string }[] } };

function normalize(raw: unknown): FaqContent {
  if (raw && typeof raw === 'object' && 'groups' in (raw as FaqContent) && Array.isArray((raw as FaqContent).groups)) {
    const f = raw as FaqContent;
    return { title: f.title || DEFAULT_FAQ.title, intro: f.intro || DEFAULT_FAQ.intro, groups: f.groups };
  }
  return DEFAULT_FAQ;
}

export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  title: 'سوالات متداول',
  description: `پاسخ پرسش‌های رایج دربارهٔ حساب کاربری، سفارش، پرداخت، ارسال و پشتیبانی ${BRAND.name}.`,
  alternates: { canonical: '/faq' },
};

/** Server-rendered so the questions are in the HTML (#20). */
export default async function FaqPage() {
  const site = await fetchSite<Site>();
  const faq: FaqContent = site?.faq ? normalize(site.faq) : DEFAULT_FAQ;

  const groups = faq.groups || [];
  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: groups.flatMap((g) => (g.items || []).map((it) => ({
      '@type': 'Question', name: it.q, acceptedAnswer: { '@type': 'Answer', text: it.a },
    }))),
  };

  return (
    <div className="stack fade-up faq-page">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, '\\u003c') }} />
      <h1 style={{ margin: 0 }}>{faq.title || t.support.faq}</h1>
      <p className="muted" style={{ margin: 0 }}>{faq.intro || t.support.faq_intro}</p>
      <nav className="row faq-jump" aria-label="موضوعات">
        {groups.map((g) => (
          <a key={g.id} className="chip" href={`#${g.id}`}>{g.title}</a>
        ))}
      </nav>
      {groups.map((g: FaqGroup) => (
        <section key={g.id} id={g.id} className="card stack faq-group">
          <h2 style={{ margin: 0 }}>{g.title}</h2>
          {(g.items || []).map((item, i) => (
            <details key={i} className="faq-item">
              <summary>{item.q}</summary>
              <p className="muted" style={{ margin: '0.75rem 0 0' }}>{item.a}</p>
            </details>
          ))}
        </section>
      ))}
      <p className="muted">
        پاسخ موردنظر را پیدا نکردید؟ <Link className="touch-target-link" href="/support">صفحه پشتیبانی</Link> یا <Link href="/consult?type=product_inquiry">استعلام کالا</Link>.
      </p>
    </div>
  );
}
