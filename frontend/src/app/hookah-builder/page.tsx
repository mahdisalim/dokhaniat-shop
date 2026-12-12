import type { Metadata } from 'next';
import HookahBuilderClient from '@/components/shop/HookahBuilderClient';

export const metadata: Metadata = {
  title: 'ست‌ساز قلیان',
  description: 'ساخت و ذخیرهٔ ست قلیان با قطعات و پیشنهادهای واقعی فروشگاه.',
};

type Query = Record<string, string | string[] | undefined>;

export default function HookahBuilderPage({ searchParams }: { searchParams?: Query }) {
  const suggestedFlavor = Array.isArray(searchParams?.flavor) ? searchParams.flavor[0] : searchParams?.flavor;
  const suggestedFlavorLabel = Array.isArray(searchParams?.flavor_label) ? searchParams.flavor_label[0] : searchParams?.flavor_label;
  return <HookahBuilderClient suggestedFlavor={suggestedFlavor} suggestedFlavorLabel={suggestedFlavorLabel} />;
}
