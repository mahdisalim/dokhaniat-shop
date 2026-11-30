import { BRAND } from '@/lib/brand';
import type { MetadataRoute } from 'next';
import { fetchJson, fetchProjects, fetchSections } from '@/lib/server-catalog';
import { productHref } from '@/lib/productHref';
import { FEATURES } from '@/lib/features';

export const dynamic = 'force-dynamic';

type Sec = { slug: string; subcategories?: { slug: string; is_default?: boolean; hidden?: boolean }[] };
type Prod = { id: number; slug?: string | null };
type Proj = { slug: string };

/** Built from the catalog: products, sections/subsections and projects (#21). */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const base = (process.env.PUBLIC_BASE_URL || BRAND.shopUrl).replace(/\/$/, '');
  const now = new Date();
  const url = (path: string, priority: number, changeFrequency: 'daily' | 'weekly' | 'monthly' = 'weekly') =>
    ({ url: `${base}${path}`, lastModified: now, changeFrequency, priority });
  const out: MetadataRoute.Sitemap = [
    url('/', 1, 'daily'),
    url('/shop', 0.9, 'daily'),
    ...(FEATURES.projects ? [url('/solutions', 0.8), url('/projects', 0.7)] : []),
    url('/become-vendor', 0.6, 'monthly'),
    url('/support', 0.5, 'monthly'),
    url('/faq', 0.5, 'monthly'),
    ...(FEATURES.smartPlanner ? [url('/builder', 0.6, 'monthly')] : []),
    url('/guides', 0.6, 'weekly'),
  ];
  const [sections, products, projects, articles] = await Promise.all([
    fetchSections<Sec[]>(),
    fetchJson<Prod[]>('/products'),
    FEATURES.projects ? fetchProjects<Proj[]>('') : Promise.resolve([] as Proj[]),
    fetchJson<{ slug: string; updated_at?: string | null; published_at?: string | null }[]>('/articles'),
  ]);
  const tags = await fetchJson<{ slug: string }[]>('/article-tags');
  for (const s of sections || []) {
    out.push(url(`/category/${encodeURIComponent(s.slug)}`, 0.8));
    for (const sub of s.subcategories || []) {
      if (sub.is_default || sub.hidden) continue;
      out.push(url(`/category/${encodeURIComponent(s.slug)}/${encodeURIComponent(sub.slug)}`, 0.7));
    }
  }
  for (const p of products || []) out.push(url(productHref(p), 0.8, 'daily'));
  for (const p of projects || []) out.push(url(`/projects/${encodeURIComponent(p.slug)}`, 0.6, 'monthly'));
  for (const a of articles || []) {
    const lm = a.updated_at || a.published_at;
    out.push({ ...url(`/guides/${encodeURIComponent(a.slug)}`, 0.6, 'monthly'), lastModified: lm ? new Date(lm) : now });
  }
  for (const t of tags || []) out.push(url(`/guides/tag/${encodeURIComponent(t.slug)}`, 0.4, 'weekly'));
  const content = await fetchJson<{videos:number[]; creators:string[]}>('/creator-sitemap');
  for (const id of content?.videos || []) out.push(url('/videos/'+id,0.7));
  for (const slug of content?.creators || []) out.push(url('/creators/'+encodeURIComponent(slug),0.6));
  return out;
}
