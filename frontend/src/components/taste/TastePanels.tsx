'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { formatToman, formatJalali } from '@/lib/i18n';
import { productHref } from '@/lib/productHref';

export type TasteProduct = {
  id: number;
  name_fa: string;
  slug?: string | null;
  image_path?: string | null;
  price_toman?: number | null;
  available?: number;
  reasons?: string[];
};

export type TasteProfileResult = {
  test_key: string;
  created_at?: string | null;
  recommendations?: {
    recommendations?: {
      by_dimension?: { dimension_key: string; items: TasteProduct[] }[];
    };
  };
};

const TEST_LABELS: Record<string, string> = {
  general: 'طعم‌شناسی عمومی', hookah: 'انتخاب قلیان', pipe: 'انتخاب پیپ',
  vape: 'انتخاب ویپ', cigarette: 'انتخاب سیگار',
};

export function tasteTestHref(testKey: string): string {
  return testKey === 'general' ? '/taste-test' : `/taste-test/${encodeURIComponent(testKey)}`;
}

export function getStaleTasteResults(results: TasteProfileResult[], days: number | null, now = Date.now()): TasteProfileResult[] {
  if (!days || days <= 0) return [];
  const maxAge = days * 24 * 60 * 60 * 1000;
  return results.filter((result) => {
    if (!result.created_at) return false;
    const createdAt = new Date(result.created_at).getTime();
    return Number.isFinite(createdAt) && now - createdAt >= maxAge;
  });
}

export function TasteRetakeReminder({ results, days }: { results: TasteProfileResult[]; days: number | null }) {
  const [now, setNow] = useState(0);
  useEffect(() => { setNow(Date.now()); }, [results, days]);
  const stale = now ? getStaleTasteResults(results, days, now) : [];
  if (!stale.length) return null;
  return (
    <aside className="taste-retake-reminder" aria-label="یادآوری به‌روزرسانی نتیجه">
      <span>اگر سلیقه‌تان تغییر کرده، نتیجهٔ این آزمون‌ها را به‌روز کنید:</span>
      <div className="taste-actions">
        {stale.map((result) => <Link key={result.test_key} className="btn sm secondary" href={tasteTestHref(result.test_key)}>
          انجام دوبارهٔ {TEST_LABELS[result.test_key] || 'آزمون'}
        </Link>)}
      </div>
    </aside>
  );
}

export function TasteRecommendationsRail({ tests }: { tests: TasteProfileResult[] }) {
  const items = new Map<number, TasteProduct>();
  for (const test of tests) {
    for (const group of test.recommendations?.recommendations?.by_dimension || []) {
      for (const item of group.items || []) if (!items.has(item.id)) items.set(item.id, item);
    }
  }
  const products = [...items.values()].slice(0, 8);
  if (!products.length) return null;
  return (
    <section className="taste-recommendations" aria-labelledby="taste-recommendations-title">
      <div className="taste-recommendations-head">
        <h2 id="taste-recommendations-title">پیشنهاد برای شما</h2>
        <Link href="/account/taste">نتایج سلیقهٔ من</Link>
      </div>
      <div className="taste-recommendation-rail" role="list" aria-label="کالاهای پیشنهادی بر پایهٔ پاسخ‌های شما">
        {products.map((item) => (
          <article className="taste-product" role="listitem" key={item.id}>
            <div className="taste-product-main">
              {item.image_path && <img src={item.image_path} alt="" loading="lazy" width={64} height={64} />}
              <div>
                <Link className="taste-product-name" href={productHref(item)}>{item.name_fa}</Link>
                {item.price_toman != null && item.price_toman > 0
                  ? <p className="muted">از {formatToman(item.price_toman)} تومان</p>
                  : <p className="muted">قیمت در صفحهٔ کالا نمایش داده می‌شود.</p>}
              </div>
            </div>
            {!!item.reasons?.length && <p className="taste-reasons">{item.reasons[0]}</p>}
          </article>
        ))}
      </div>
    </section>
  );
}

export function TasteResultDate({ value }: { value?: string | null }) {
  return value ? <time dateTime={value}>{formatJalali(value)}</time> : <span>تاریخ ثبت نشده</span>;
}
