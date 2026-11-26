/** Canonical storefront URL of a product: /product/<slug> when it has one (#20). */
export function productHref(p: { id: number; slug?: string | null }): string {
  const slug = (p.slug || '').trim();
  if (slug && !/^\d+$/.test(slug)) return `/product/${encodeURIComponent(slug)}`;
  return `/product/${p.id}`;
}
