import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import { fetchJson } from '@/lib/server-catalog';
import type { ArticleCard as A } from '@/lib/plan';
import GuidesListing, { type CatCount, type TagCount } from '@/components/blog/GuidesListing';
import '@/styles/sections.css';

export const dynamic = 'force-dynamic';

type SP = { [k: string]: string | string[] | undefined };
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || '';

export async function generateMetadata({ searchParams }: { searchParams: SP }): Promise<Metadata> {
  const cat = one(searchParams.category);
  return {
    title: cat ? `${cat} | بلاگ ${BRAND.name}` : 'بلاگ و راهنماها',
    description: `مقاله‌های آموزشی ${BRAND.name} دربارهٔ خانه و ساختمان هوشمند، BMS، انتخاب تجهیزات و فرایند مشاوره و نصب.`,
    alternates: { canonical: cat ? `/guides?category=${encodeURIComponent(cat)}` : '/guides' },
  };
}

export default async function GuidesPage({ searchParams }: { searchParams: SP }) {
  const cat = one(searchParams.category);
  const [articles, cats, tags] = await Promise.all([
    fetchJson<A[]>(`/articles${cat ? `?category=${encodeURIComponent(cat)}` : ''}`, 60).then((r) => r || []),
    fetchJson<CatCount[]>('/article-categories', 60).then((r) => r || []),
    fetchJson<TagCount[]>('/article-tags', 60).then((r) => r || []),
  ]);
  return <GuidesListing articles={articles} cats={cats} tags={tags} cat={cat} />;
}
