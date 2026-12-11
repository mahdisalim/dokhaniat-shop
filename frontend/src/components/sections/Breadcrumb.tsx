import Link from 'next/link';
import { safeJsonLd } from '@/lib/safe-jsonld.mjs';

export type Crumb = { label: string; href?: string };

/** Accessible breadcrumb (RTL) with JSON-LD for SEO. */
export default function Breadcrumb({ items }: { items: Crumb[] }) {
  const all: Crumb[] = [{ label: 'خانه', href: '/' }, ...items];
  const ld = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: all.map((c, i) => ({
      '@type': 'ListItem', position: i + 1, name: c.label, ...(c.href ? { item: c.href } : {}),
    })),
  };
  return (
    <nav className="breadcrumb" aria-label="مسیر صفحه">
      <ol>
        {all.map((c, i) => {
          const last = i === all.length - 1;
          return (
            <li key={`${c.label}-${i}`}>
              {c.href && !last ? <Link href={c.href}>{c.label}</Link> : <span aria-current={last ? 'page' : undefined}>{c.label}</span>}
            </li>
          );
        })}
      </ol>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: safeJsonLd(ld) }} />
    </nav>
  );
}
