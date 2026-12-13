import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import StaticPage from '@/components/StaticPage';
import { fetchSite } from '@/lib/server-catalog';

type Page = { slug: string; title: string; body?: string[] | string };

export const dynamic = 'force-dynamic';

async function load(slug: string): Promise<Page | null> {
  const data = await fetchSite<{ site?: { pages?: Page[] } }>();
  return (data?.site?.pages || []).find((p) => p && p.slug === slug) || null;
}

export async function generateMetadata(props: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const p = await load(params.slug);
  return p ? { title: p.title, alternates: { canonical: `/pages/${p.slug}` } } : { title: 'صفحه پیدا نشد', robots: { index: false } };
}

/** Static content pages (about, shipping, returns, terms, privacy …) from site.pages in the content pack. */
export default async function ContentPage(props: { params: Promise<{ slug: string }> }) {
  const params = await props.params;
  const p = await load(params.slug);
  if (!p) notFound();
  const paras = Array.isArray(p.body) ? p.body : String(p.body || '').split(/\n{2,}/);
  return <StaticPage title={p.title} paras={paras} />;
}

