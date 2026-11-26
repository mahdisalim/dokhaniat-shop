import { BRAND } from '@/lib/brand';
import type { MetadataRoute } from 'next';

export const dynamic = 'force-dynamic';

/** #21: keep private/transactional pages out of crawlers, point to the sitemap. */
export default function robots(): MetadataRoute.Robots {
  const base = (process.env.PUBLIC_BASE_URL || BRAND.shopUrl).replace(/\/$/, '');
  return {
    rules: [{
      userAgent: '*',
      allow: '/',
      disallow: ['/cart', '/checkout', '/payment', '/account', '/api/', '/login', '/register', '/forgot', '/login-required', '/compare', '/wishlist'],
    }],
    sitemap: `${base}/sitemap.xml`,
    host: base,
  };
}
