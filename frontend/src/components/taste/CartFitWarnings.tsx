'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { productHref } from '@/lib/productHref';
import { placementOn, type TastePlacements } from '@/lib/tastePlacements';
import { trackTasteBuilderEvent } from '@/lib/tasteBuilderEvents';

type CartLine = { product_id: number; qty: number };
type MiniProduct = { id: number; name_fa: string; slug?: string | null; image_path?: string | null };
type ProductInfo = { id: number; name_fa: string; product_type?: string; requires?: MiniProduct[] };
type Slot = { key: string; kind: string; product_type_key?: string | null };
type Issue = { code?: string; reason_fa?: string; message_fa?: string };

export default function CartFitWarnings({ items, placements }: { items: CartLine[]; placements?: TastePlacements }) {
  const [lines, setLines] = useState<{ owner: ProductInfo; required: MiniProduct }[]>([]);
  const [compatibility, setCompatibility] = useState<string[]>([]);
  const missingEnabled = FEATURES.hookahBuilder && placementOn(placements, 'cart_missing_parts');
  const compatibilityEnabled = FEATURES.hookahBuilder && placementOn(placements, 'cart_compatibility');

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLines([]);
      setCompatibility([]);
      if ((!missingEnabled && !compatibilityEnabled) || !items.length) return;
      const uniqueItems = [...new Map(items.map((item) => [item.product_id, item] as const)).values()];
      const products = await Promise.all(uniqueItems.map((item) =>
        api<ProductInfo>(`/catalog/products/${item.product_id}`, { auth: false }).catch(() => null),
      ));
      if (cancelled) return;
      const known = products.filter((item): item is ProductInfo => !!item);
      const cartIds = new Set(uniqueItems.map((item) => item.product_id));
      if (missingEnabled) {
        const missing = known.flatMap((owner) => (owner.requires || [])
          .filter((required) => !cartIds.has(required.id))
          .map((required) => ({ owner, required })));
        setLines([...new Map(missing.map((entry) => [`${entry.owner.id}:${entry.required.id}`, entry] as const)).values()]);
      }
      if (!compatibilityEnabled) return;
      try {
        const slots = await api<Slot[]>('/catalog/hookah-builder/slots', { auth: false });
        const slotByType = new Map((slots || []).filter((slot) => slot.kind === 'product' && slot.product_type_key)
          .map((slot) => [slot.product_type_key!, slot.key] as const));
        const productById = new Map(known.map((product) => [product.id, product] as const));
        const checkItems = uniqueItems.flatMap((item) => {
          const product = productById.get(item.product_id);
          const slot = product?.product_type ? slotByType.get(product.product_type) : undefined;
          return slot ? [{ slot, product_id: item.product_id, qty: item.qty }] : [];
        });
        const uniqueSlots = [...new Set(checkItems.map((item) => item.slot))];
        if (uniqueSlots.length < 2) return;
        const result = await api<{ errors?: Issue[]; warnings?: Issue[] }>('/catalog/hookah-builder/cart-check', {
          method: 'POST', auth: false, body: JSON.stringify({ items: checkItems }),
        });
        const issues = [...(result.errors || []), ...(result.warnings || [])]
          .filter((issue) => ['incompatible_products', 'compatibility_unknown', 'adapter_required'].includes(issue.code || ''));
        [...new Set(issues.map((issue) => issue.code).filter((code): code is string => Boolean(code)))].forEach((warningCode) => {
          trackTasteBuilderEvent({ event: 'warning', warning_code: warningCode });
        });
        const messages = issues.map((issue) => issue.reason_fa || issue.message_fa || (
          issue.code === 'adapter_required' ? 'برای اتصال بعضی قطعات سبد، رابط تبدیل لازم است.' :
          issue.code === 'compatibility_unknown' ? 'سازگاری بعضی قطعات سبد هنوز مشخص نشده است.' :
          'بین بعضی قطعات سبد ناسازگاری ثبت شده است.'
        ));
        if (!cancelled) setCompatibility([...new Set(messages)]);
      } catch {
        if (!cancelled) setCompatibility([]);
      }
    }
    void load().catch(() => { if (!cancelled) { setLines([]); setCompatibility([]); } });
    return () => { cancelled = true; };
  }, [items, missingEnabled, compatibilityEnabled]);

  if (!lines.length && !compatibility.length) return null;
  return (
    <aside className="card cart-fit-warnings" aria-label="بررسی سازگاری و قطعات سبد">
      {lines.length > 0 && <section className="stack">
        <h2>قطعهٔ لازم جا مانده</h2>
        <ul>{lines.map(({ owner, required }) => <li key={`${owner.id}:${required.id}`}>
          برای «{owner.name_fa}»، <Link href={productHref(required)}>{required.name_fa}</Link> را هم به سبد اضافه کنید.
        </li>)}</ul>
      </section>}
      {compatibility.length > 0 && <section className="stack">
        <h2>سازگاری قطعات</h2>
        <ul>{compatibility.map((message, index) => <li key={`${index}:${message}`}>{message}</li>)}</ul>
      </section>}
    </aside>
  );
}
