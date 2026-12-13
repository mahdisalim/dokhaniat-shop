import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { fetchJson } from '@/lib/server-catalog';
import type { Article } from '@/lib/plan';
import ArticleView from '@/components/blog/ArticleView';
import '@/styles/sections.css';

export const dynamic = 'force-dynamic';

async function load(slug: string) {
  return fetchJson<Article>(`/articles/${encodeURIComponent(decodeURIComponent(slug))}`);
}

export async function generateMetadata(props: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const a = await load(params.slug);
  if (!a) return { title: 'مقاله پیدا نشد', robots: { index: false } };
  const title = a.meta_title_fa || a.title_fa;
  const description = a.meta_description_fa || a.excerpt_fa || undefined;
  const url = `/guides/${a.slug}`;
  return {
    title, description, alternates: { canonical: url },
    openGraph: { type: 'article', title, description, url, images: a.cover_path ? [{ url: a.cover_path }] : undefined,
      publishedTime: a.published_at || undefined, modifiedTime: a.updated_at || undefined },
  };
}

export default async function ArticlePage(props: { params: Promise<{ slug: string }> }) {
  const params = await props.params;
  const a = await load(params.slug);
  if (!a) notFound();
  const base = (process.env.PUBLIC_BASE_URL || '').replace(/\/$/, '');
  const ld = {
    '@context': 'https://schema.org',
    '@type': 'Article',
    headline: a.title_fa,
    description: a.meta_description_fa || a.excerpt_fa || undefined,
    image: a.cover_path ? [`${base}${a.cover_path}`] : undefined,
    datePublished: a.published_at || undefined,
    dateModified: a.updated_at || a.published_at || undefined,
    author: a.author_fa ? { '@type': 'Organization', name: a.author_fa } : undefined,
    publisher: { '@type': 'Organization', name: `${BRAND.name}`, logo: { '@type': 'ImageObject', url: `${base}/images/logo.png?v=2` } },
    mainEntityOfPage: `${base}/guides/${a.slug}`,
    articleSection: a.category_fa || undefined,
    keywords: (a.tags || []).join('، ') || undefined,
  };
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(ld).replace(/</g, '\\u003c') }} />
      <ArticleView a={a} />
    </>
  );
}
