import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { fetchJson } from '@/lib/server-catalog';
import type { ArticleCard as A } from '@/lib/plan';
import GuidesListing, { type CatCount, type TagCount } from '@/components/blog/GuidesListing';
import '@/styles/sections.css';

export const dynamic = 'force-dynamic';

const dec = (s: string) => { try { return decodeURIComponent(s); } catch { return s; } };

async function load(slug: string) {
  const key = dec(slug);
  const [articles, tags] = await Promise.all([
    fetchJson<A[]>(`/articles?tag=${encodeURIComponent(key)}`, 60).then((r) => r || []),
    fetchJson<TagCount[]>('/article-tags', 60).then((r) => r || []),
  ]);
  const tag = tags.find((t) => t.slug === key) || null;
  return { key, articles, tags, tag };
}

export async function generateMetadata(props: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const { key, articles, tag } = await load(params.slug);
  if (!tag || !articles.length) return { title: 'برچسب پیدا نشد', robots: { index: false } };
  return {
    title: `#${tag.name_fa} | بلاگ ${BRAND.name}`,
    description: `${articles.length.toLocaleString('fa-IR')} مقالهٔ آموزشی ${BRAND.name} با برچسب «${tag.name_fa}»؛ راهنمای انتخاب و نگهداری.`,
    alternates: { canonical: `/guides/tag/${encodeURIComponent(key)}` },
  };
}

export default async function GuideTagPage(props: { params: Promise<{ slug: string }> }) {
  const params = await props.params;
  const { articles, tags, tag } = await load(params.slug);
  if (!tag || !articles.length) notFound();
  const cats = await fetchJson<CatCount[]>('/article-categories', 60).then((r) => r || []);
  return <GuidesListing articles={articles} cats={cats} tags={tags} tag={tag} />;
}
