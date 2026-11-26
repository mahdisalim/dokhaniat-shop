import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { fetchSite } from '@/lib/server-catalog';
import StaticPage from '@/components/StaticPage';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: 'درباره ما', alternates: { canonical: '/about' } };

export default async function AboutPage() {
  const data = await fetchSite<{ site?: { pages?: { slug: string; title: string; body?: string[] | string }[] } }>();
  const p = (data?.site?.pages || []).find((x) => x && x.slug === 'about');
  if (!p) notFound();
  const paras = Array.isArray(p.body) ? p.body : String(p.body || '').split(/\n{2,}/);
  return <StaticPage title={p.title} paras={paras} />;
}
