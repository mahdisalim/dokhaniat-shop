'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { guestHeaders } from '@/lib/guest';
import { FEATURES } from '@/lib/features';
import { getStaleTasteResults, TasteRecommendationsRail, TasteRetakeReminder, type TasteProfileResult } from '@/components/taste/TastePanels';

type TasteSettings = { retake_after_days: number | null };

export default function TasteHomePersonalized() {
  const [tests, setTests] = useState<TasteProfileResult[]>([]);
  const [days, setDays] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    if (!FEATURES.tasteTest) { setLoaded(true); return; }
    let cancelled = false;
    Promise.all([
      api<{ tests?: TasteProfileResult[] }>('/catalog/taste/me/recommendations', { headers: guestHeaders() }).catch(() => ({ tests: [] })),
      api<TasteSettings>('/catalog/taste/settings', { auth: false }).catch(() => ({ retake_after_days: null })),
    ]).then(([recommendations, settings]) => {
      if (cancelled) return;
      setTests(Array.isArray(recommendations.tests) ? recommendations.tests : []);
      setDays(settings.retake_after_days);
    }).finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [FEATURES.tasteTest]);

  if (!loaded) return null;
  const hasProducts = tests.some((test) => (test.recommendations?.recommendations?.by_dimension || []).some((group) => group.items?.length));
  const hasReminder = getStaleTasteResults(tests, days).length > 0;
  if (!hasProducts && !hasReminder) return null;
  return (
    <section className="mk-section taste-home-personalized" aria-label="پیشنهادهای شخصی شما">
      <TasteRetakeReminder results={tests} days={days} />
      <TasteRecommendationsRail tests={tests} />
      {hasProducts && <p className="muted taste-home-note">پیشنهادها از نتیجه‌های فعال آزمون‌های شما گرفته شده‌اند.</p>}
      <Link href="/account/taste" className="mk-more">مدیریت نتایج سلیقه ←</Link>
    </section>
  );
}
