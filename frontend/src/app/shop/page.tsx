import { BRAND } from '@/lib/brand';
import type { Metadata } from 'next';
import ShopClient, { type ShopCat } from './ShopClient';
import type { ProductCardData } from '@/components/ui/ProductCard';
import { fetchCategories, fetchJson } from '@/lib/server-catalog';
import { storefrontName } from '@/lib/display';
import { cookies } from 'next/headers';
import { FEATURES } from '@/lib/features';

export const dynamic = 'force-dynamic';

type SP = { [k: string]: string | string[] | undefined };
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || '';

export async function generateMetadata(props: { searchParams: Promise<SP> }): Promise<Metadata> {
  const searchParams = await props.searchParams;
  const slug = one(searchParams.category_slug);
  let title = 'فروشگاه';
  if (slug) {
    const cats = (await fetchCategories<ShopCat[]>()) || [];
    const c = cats.find((x) => x.slug === slug);
    if (c) title = `${storefrontName(c.name_fa)} · فروشگاه`;
  }
  return {
    title,
    description: `خرید از فروشندگان ${BRAND.name}: فیلتر بر اساس دسته، زیر‌دسته، برند، مشخصات و موجودی.`,
    alternates: { canonical: slug ? `/shop?category_slug=${encodeURIComponent(slug)}` : '/shop' },
  };
}

/** Server-renders the first page of products so crawlers and first paint see real content (#20). */
export default async function ShopPage(props: { searchParams: Promise<SP> }) {
  const searchParams = await props.searchParams;
  const cats = (await fetchCategories<ShopCat[]>()) || [];
  const legacyRaw = one(searchParams.category);
  const legacyCatId = legacyRaw ? Number(legacyRaw) : null;
  const cat = one(searchParams.category_slug) || (legacyCatId ? (cats.find((c) => c.id === legacyCatId)?.slug || '') : '');
  const sub = one(searchParams.sub);
  const q = one(searchParams.q);
  const sort = one(searchParams.sort) || 'newest';
  const inStock = one(searchParams.in_stock) === '1';
  const requestedMode = one(searchParams.mode);
  const cookieStore = await cookies();
  const selectedMode = FEATURES.wholesale && (requestedMode === 'wholesale' || (requestedMode !== 'retail' && cookieStore.get('buy_mode')?.value === 'wholesale')) ? 'wholesale' : 'retail';
  const params = new URLSearchParams();
  if (selectedMode === 'wholesale') params.set('mode', 'wholesale');
  if (cat) params.set('category_slug', cat);
  else if (legacyCatId) params.set('category_id', String(legacyCatId));
  if (sub) params.set('subcategory_slug', sub);
  if (q.trim()) params.set('q', q.trim());
  if (sort !== 'newest') params.set('sort', sort);
  if (inStock) params.set('in_stock', 'true');
  const type = one(searchParams.product_type);
  if (type) params.set('product_type', type);
  const productIds = one(searchParams.product_ids);
  if (productIds) params.set('product_ids', productIds);
  const spec = Object.entries(searchParams)
    .filter(([k, v]) => k.startsWith('spec.') && one(v as any))
    .map(([k, v]) => [k.slice(5), one(v as any)] as const)
    .sort();
  for (const [k, v] of spec) params.set(`spec.${k}`, v);
  const specQs = spec.map(([k, v]) => `${k}=${v}`).join('&');
  const qs = params.toString() ? `?${params}` : '';
  const products = await fetchJson<ProductCardData[]>(`/products${qs}`);
  const key = `${cat}|${sub}|${q}|${sort}|${inStock}|${legacyCatId}|${type}|${productIds}|${specQs}`;
  return <ShopClient initial={{ cats, products, key, mode: selectedMode }} />;
}
