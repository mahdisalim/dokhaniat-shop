'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import ProductCard, { type ProductCardData } from '@/components/ui/ProductCard';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { formatToman } from '@/lib/i18n';
import { productHref } from '@/lib/productHref';
import { placementOn, type TastePlacements } from '@/lib/tastePlacements';

type Offer = { id: number; price_toman: number | null; in_stock: boolean };
type FitCandidate = {
  id: number; name_fa: string; slug?: string | null; image_path?: string | null;
  offers?: Offer[]; compatibility?: { status?: string; pairs?: { status?: string; reason_fa?: string }[] };
};
type BuilderSlot = { key: string; kind: string; product_type_key?: string | null };

function bestOffer(candidate: FitCandidate) {
  return [...(candidate.offers || [])]
    .filter((offer) => offer.in_stock && offer.price_toman != null)
    .sort((a, b) => Number(a.price_toman) - Number(b.price_toman))[0];
}

export default function ProductTastePlacements({ product, placements }: {
  product: { id: number; product_type?: string };
  placements?: TastePlacements;
}) {
  const [substitutes, setSubstitutes] = useState<ProductCardData[]>([]);
  const [compatible, setCompatible] = useState<FitCandidate[]>([]);
  const [builderType, setBuilderType] = useState(false);
  const [loading, setLoading] = useState(false);
  const showSubstitutes = FEATURES.tasteTest && placementOn(placements, 'product_substitutes') && !!product.product_type;
  const useBuilder = FEATURES.hookahBuilder && (
    placementOn(placements, 'product_compatible') || placementOn(placements, 'product_builder_cta')
  );

  useEffect(() => {
    let cancelled = false;
    const jobs: Promise<void>[] = [];
    if (showSubstitutes) {
      jobs.push(api<ProductCardData[]>(`/catalog/products?product_type=${encodeURIComponent(product.product_type!)}&in_stock=true&sort=popular`, { auth: false })
        .then((rows) => { if (!cancelled) setSubstitutes((rows || []).filter((row) => row.id !== product.id).slice(0, 4)); })
        .catch(() => { if (!cancelled) setSubstitutes([]); }));
    } else setSubstitutes([]);
    if (useBuilder) {
      setLoading(true);
      jobs.push(api<BuilderSlot[]>('/catalog/hookah-builder/slots', { auth: false })
        .then(async (slots) => {
          const slot = (slots || []).find((row) => row.kind === 'product' && row.product_type_key === product.product_type);
          if (!slot) return;
          if (!cancelled) setBuilderType(true);
          if (FEATURES.hookahBuilder && placementOn(placements, 'product_compatible')) {
            const result = await api<{ slots?: { candidates?: FitCandidate[] }[] }>(`/catalog/hookah-builder/compatible-with/${product.id}`, { auth: false });
            const rows = (result.slots || []).flatMap((entry) => entry.candidates || [])
              .filter((candidate) => ['compatible', 'needs_adapter'].includes(candidate.compatibility?.status || '') && !!bestOffer(candidate));
            if (!cancelled) setCompatible(rows.slice(0, 6));
          }
        })
        .catch(() => { if (!cancelled) setCompatible([]); })
        .finally(() => { if (!cancelled) setLoading(false); }));
    } else {
      setBuilderType(false);
      setCompatible([]);
    }
    return () => { cancelled = true; };
  }, [product.id, product.product_type, placements, showSubstitutes, useBuilder]);

  if (!showSubstitutes && !useBuilder) return null;
  const showBuilderCta = FEATURES.hookahBuilder && builderType && placementOn(placements, 'product_builder_cta');
  const showCompatible = FEATURES.hookahBuilder && builderType && placementOn(placements, 'product_compatible') && compatible.length > 0;
  if (!substitutes.length && !showBuilderCta && !showCompatible && !loading) return null;

  return (
    <div className="product-fitment stack">
      {showBuilderCta && <aside className="product-fitment-cta card">
        <div><strong>ست را با این کامل کن</strong><p>این قطعه در ست‌ساز از کاتالوگ و موجودی فروش بررسی می‌شود.</p></div>
        <Link className="btn sm" href={`/hookah-builder?product_id=${product.id}`}>رفتن به ست‌ساز</Link>
      </aside>}
      {!!substitutes.length && <section className="stack" aria-labelledby="product-substitutes-title">
        <h2 id="product-substitutes-title" style={{ margin: 0 }}>جایگزین‌ها</h2>
        <div className="related-row">{substitutes.map((item) => <ProductCard key={item.id} p={item} variant="compact" />)}</div>
      </section>}
      {showCompatible && <section className="stack" aria-labelledby="product-compatible-title">
        <h2 id="product-compatible-title" style={{ margin: 0 }}>سازگار با این</h2>
        <div className="fitment-candidates">
          {compatible.map((candidate) => {
            const offer = bestOffer(candidate)!;
            const adapter = candidate.compatibility?.status === 'needs_adapter';
            return <article className="card fitment-candidate" key={candidate.id}>
              <Link href={productHref(candidate)} className="fitment-candidate-link">
                {candidate.image_path && <img src={candidate.image_path} alt="" width={72} height={72} loading="lazy" />}
                <span>{candidate.name_fa}</span>
              </Link>
              <span className="muted">{adapter ? 'با رابط تبدیل' : 'سازگار'}</span>
              <strong>{formatToman(offer.price_toman!)} تومان</strong>
            </article>;
          })}
        </div>
      </section>}
    </div>
  );
}
