import HookahBuilderClient from '@/components/shop/HookahBuilderClient';

type Query = Record<string, string | string[] | undefined>;

export default async function SharedHookahBuildPage(
  props: { params: Promise<{ code: string }>; searchParams?: Promise<Query> }
) {
  const searchParams = await props.searchParams;
  const params = await props.params;
  const suggestedFlavor = Array.isArray(searchParams?.flavor) ? searchParams.flavor[0] : searchParams?.flavor;
  const suggestedFlavorLabel = Array.isArray(searchParams?.flavor_label) ? searchParams.flavor_label[0] : searchParams?.flavor_label;
  return <HookahBuilderClient code={params.code} suggestedFlavor={suggestedFlavor} suggestedFlavorLabel={suggestedFlavorLabel} />;
}
