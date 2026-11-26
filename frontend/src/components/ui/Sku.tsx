/** #35: SKU / model codes stay Latin and LTR so customers can copy and search them. Server-safe. */
export default function Sku({ code, className = '' }: { code?: string | null; className?: string }) {
  if (!code) return null;
  return <bdi dir="ltr" className={`ltr-num ${className}`.trim()} translate="no">{code}</bdi>;
}
