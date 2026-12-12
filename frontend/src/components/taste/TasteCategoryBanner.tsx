import Link from 'next/link';
import { FEATURES } from '@/lib/features';
import { placementOn, tasteCategoryPlacementKey, tasteTestHref, type TastePlacements } from '@/lib/tastePlacements';

export default function TasteCategoryBanner({ categorySlug, placements }: { categorySlug: string; placements?: TastePlacements }) {
  const href = tasteTestHref(categorySlug);
  const placementKey = tasteCategoryPlacementKey(categorySlug);
  if (!FEATURES.tasteTest || !placementKey || !placementOn(placements, placementKey) || !href) return null;
  return (
    <aside className="taste-category-banner" aria-label="راهنمای انتخاب این دسته">
      <div>
        <strong>تست مخصوص این دسته</strong>
        <p>با چند پاسخ کوتاه، راهنمایی متناسب با انتخابتان ببینید.</p>
      </div>
      <Link href={href} className="btn sm">شروع راهنما</Link>
    </aside>
  );
}
