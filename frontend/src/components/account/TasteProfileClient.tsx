'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { guestHeaders } from '@/lib/guest';
import { FEATURES } from '@/lib/features';
import { TASTE_RESULTS_CHANGED_EVENT } from '@/lib/taste';
import { trackTasteBuilderEvent } from '@/lib/tasteBuilderEvents';
import { TasteRecommendationsRail, TasteRetakeReminder, TasteResultDate, tasteTestHref, type TasteProfileResult } from '@/components/taste/TastePanels';

type ProfileLine = { question_fa: string; label_fa: string };
type TasteResult = TasteProfileResult & { id: number; profile: Record<string, ProfileLine[]> };
type TasteSettings = { retake_after_days: number | null };

const TEST_LABELS: Record<string, string> = {
  general: 'طعم‌شناسی عمومی', hookah: 'انتخاب قلیان', pipe: 'انتخاب پیپ',
  vape: 'انتخاب ویپ', cigarette: 'انتخاب سیگار',
};

export default function TasteProfileClient() {
  const [results, setResults] = useState<TasteResult[]>([]);
  const [days, setDays] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!FEATURES.tasteTest) { setLoading(false); return; }
    try {
      const [saved, settings] = await Promise.all([
        api<TasteResult[]>('/catalog/taste/me/results', { headers: guestHeaders() }),
        api<TasteSettings>('/catalog/taste/settings', { auth: false }).catch(() => ({ retake_after_days: null })),
      ]);
      setResults(Array.isArray(saved) ? saved : []);
      setDays(settings.retake_after_days);
      setError('');
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'دریافت نتایج انجام نشد.');
    } finally {
      setLoading(false);
    }
  }, [FEATURES.tasteTest]);

  useEffect(() => {
    void load();
    const refresh = () => { void load(); };
    window.addEventListener(TASTE_RESULTS_CHANGED_EVENT, refresh);
    return () => window.removeEventListener(TASTE_RESULTS_CHANGED_EVENT, refresh);
  }, [load]);

  async function deleteResult(testKey: string) {
    if (!window.confirm('نتیجهٔ فعال این آزمون حذف شود؟')) return;
    setBusy(testKey);
    setError('');
    try {
      await api(`/catalog/taste/me/results/${encodeURIComponent(testKey)}`, { method: 'DELETE', headers: guestHeaders() });
      trackTasteBuilderEvent({ event: 'delete', test_key: testKey });
      setResults((current) => current.filter((result) => result.test_key !== testKey));
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : 'حذف نتیجه انجام نشد.');
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="stack taste-account-page">
      <header className="account-page-head">
        <h1>سلیقهٔ من</h1>
        <p className="muted">فقط آخرین نتیجهٔ فعال هر آزمون نمایش داده می‌شود.</p>
      </header>
      <TasteRetakeReminder results={results} days={days} />
      <TasteRecommendationsRail tests={results} />
      {error && <p className="taste-error" role="alert">{error}</p>}
      {loading ? <div className="card skeleton" aria-live="polite" style={{ height: 150 }} /> : results.length ? (
        <section className="taste-account-results" aria-labelledby="taste-results-title">
          <h2 id="taste-results-title">نتایج فعال</h2>
          <ul className="taste-account-result-list">
            {results.map((result) => {
              const profile = Object.values(result.profile || {}).flat();
              return <li className="card taste-account-result" key={result.test_key}>
                <div className="taste-account-result-head">
                  <div>
                    <h3>{TEST_LABELS[result.test_key] || result.test_key}</h3>
                    <p className="muted">ثبت: <TasteResultDate value={result.created_at} /></p>
                  </div>
                  <span className="taste-account-active">فعال</span>
                </div>
                {profile.length ? <ul className="taste-account-profile">
                  {profile.slice(0, 4).map((line, index) => <li key={`${line.question_fa}-${index}`}><strong>{line.question_fa}:</strong> {line.label_fa}</li>)}
                </ul> : <p className="muted">خلاصه‌ای برای نمایش ثبت نشده است.</p>}
                <div className="taste-actions">
                  <Link className="btn sm" href={tasteTestHref(result.test_key)} onClick={() => trackTasteBuilderEvent({ event: 'retake', test_key: result.test_key })}>انجام دوباره</Link>
                  <button className="btn sm secondary" type="button" disabled={busy === result.test_key} onClick={() => void deleteResult(result.test_key)}>
                    {busy === result.test_key ? 'در حال حذف…' : 'حذف نتیجه'}
                  </button>
                </div>
              </li>;
            })}
          </ul>
        </section>
      ) : (
        <section className="card stack">
          <h2>هنوز نتیجه‌ای ندارید</h2>
          <p>با یک آزمون کوتاه، پیشنهادهای کالا را بر پایهٔ سلیقهٔ خود ببینید.</p>
          <Link className="btn" href="/taste-test">شروع طعم‌شناسی</Link>
        </section>
      )}
    </div>
  );
}
