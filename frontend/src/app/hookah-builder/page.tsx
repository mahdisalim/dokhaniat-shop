import type { Metadata } from 'next';
import HookahBuilderClient from '@/components/shop/HookahBuilderClient';

export const metadata: Metadata = {
  title: 'ست‌ساز قلیان',
  description: 'ساخت و ذخیرهٔ ست قلیان با قطعات و پیشنهادهای واقعی فروشگاه.',
};

type Query = Record<string, string | string[] | undefined>;

export default async function HookahBuilderPage(props: { searchParams?: Promise<Query> }) {
  const searchParams = await props.searchParams;
  const suggestedFlavor = Array.isArray(searchParams?.flavor) ? searchParams.flavor[0] : searchParams?.flavor;
  const suggestedFlavorLabel = Array.isArray(searchParams?.flavor_label) ? searchParams.flavor_label[0] : searchParams?.flavor_label;
  const suggestedProductId = Array.isArray(searchParams?.product_id) ? searchParams.product_id[0] : searchParams?.product_id;
  return <HookahBuilderClient suggestedFlavor={suggestedFlavor} suggestedFlavorLabel={suggestedFlavorLabel} suggestedProductId={suggestedProductId} />;
}
