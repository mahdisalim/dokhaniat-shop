import {BRAND} from '@/lib/brand';
import {videoSchema} from '@/lib/videoSchema';
import type {VideoCard} from '@/components/blog/CreatorVideos';
import type { Metadata } from 'next';
import { notFound, permanentRedirect } from 'next/navigation';
import ProductClient from './ProductClient';
import { fetchJson, fetchSite } from '@/lib/server-catalog';
import { productHref } from '@/lib/productHref';
import { storefrontName, storefrontText } from '@/lib/display';
import type { TastePlacements } from '@/lib/tastePlacements';

type Product = {
  id: number; slug?: string | null; meta_title_fa?: string | null; meta_description_fa?: string | null;
  alt_fa?: string | null; name_fa: string; description_fa: string; guide_fa?: string; specs_json: string;
  price_toman: number; sku: string; image_path?: string | null;
  stock_status?: string; remaining?: number | null;
  product_type?: string;
  gallery_json?: string; avg_rating?: number; review_count?: number;
};

const CATALOG_BASE =
  process.env.CATALOG_INTERNAL_URL ||
  process.env.INTERNAL_API_BASE ||
  'http://catalog:8000';

// #32: product, related and review data may be up to 60 s old; stock is re-checked in cart/checkout.
const PRODUCT_REVALIDATE = 60;

async function getJson<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(`${CATALOG_BASE}${path}`, {
      next: { revalidate: PRODUCT_REVALIDATE },
      headers: { Accept: 'application/json' },
    });
    if (res.status === 404) return null;
    if (!res.ok) throw new Error('بارگذاری انجام نشد؛ دوباره تلاش کنید.');
    return (await res.json()) as T;
  } catch (error) {
    if (error instanceof Error && error.message === 'بارگذاری انجام نشد؛ دوباره تلاش کنید.') throw error;
    throw new Error('بارگذاری انجام نشد؛ دوباره تلاش کنید.');
  }
}

async function loadProduct(param: string): Promise<Product | null> {
  const raw = decodeURIComponent(param || '');
  if (/^\d+$/.test(raw)) return fetchJson<Product>(`/products/${raw}`, PRODUCT_REVALIDATE);
  return fetchJson<Product>(`/products/by-slug/${encodeURIComponent(raw)}`, PRODUCT_REVALIDATE);
}

function plain(s: string | null | undefined, n = 160): string {
  const t = storefrontText(String(s || '')).replace(/[#*_>`\[\]]/g, ' ').replace(/\s+/g, ' ').trim();
  return t.length > n ? `${t.slice(0, n - 1)}…` : t;
}

export async function generateMetadata(props: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const params = await props.params;
  const p = await loadProduct(params.id);
  if (!p) return { title: 'محصول پیدا نشد', robots: { index: false } };
  const name = storefrontName(p.name_fa);
  const title = p.meta_title_fa?.trim() || name;
  const description = plain(p.meta_description_fa || p.description_fa) || name;
  const img = p.image_path || '/images/placeholders/product-demo.png?v=2';
  const url = productHref(p);
  return {
    title,
    description,
    alternates: { canonical: url },
    openGraph: { type: 'website', title, description, url, images: [{ url: img, alt: p.alt_fa || name }] },
    twitter: { card: 'summary_large_image', title, description, images: [img] },
    other: p.price_toman == null ? undefined : { 'product:price:amount': String(Math.round(p.price_toman * 10)), 'product:price:currency': 'IRR' },
  };
}

export default async function ProductPage(props: { params: Promise<{ id: string }> }) {
  const params = await props.params;
  const found = await loadProduct(params.id);
  if (!found) notFound();
  // Old numeric URLs move permanently to the slug URL (#20).
  if (found && /^\d+$/.test(decodeURIComponent(params.id)) && productHref(found) !== `/product/${found.id}`) {
    permanentRedirect(productHref(found));
  }
  const id = found ? String(found.id) : params.id;
  const [product, related, reviews, site, videos] = await Promise.all([
    Promise.resolve(found),
    getJson<Product[]>(`/products/${id}/related`).then((r) => r || []),
    getJson<any[]>(`/products/${id}/reviews`).then((r) => r || []),
    fetchSite<{ site?: { product_trust_badges?: { warranty?: boolean; fast_shipping?: boolean }; taste_placements?: TastePlacements } }>(),
    found ? fetchJson<VideoCard[]>(`/products/${found.id}/videos`) : Promise.resolve(null),
  ]);
  const primary=videos?.find(v=>v.role==='primary');

  const img = product?.image_path || '/images/placeholders/product-demo.png?v=2';

  return (
    <>
      {product && (
        <link rel="preload" as="image" href={img} fetchPriority="high" />
      )}
      {primary&&<script type="application/ld+json" dangerouslySetInnerHTML={{__html:JSON.stringify(videoSchema(primary,BRAND.shopUrl)).replace(/</g,'\\u003c')}}/>}
      <ProductClient initialVideos={videos||[]}
        key={id}
        initialProduct={product}
        initialRelated={related || []}
        initialReviews={reviews || []}
        trustBadges={site?.site?.product_trust_badges}
        tastePlacements={site?.site?.taste_placements}
        initialError={product ? '' : 'این محصول پیدا نشد.'}
      />
    </>
  );
}
