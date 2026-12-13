'use client';

import Link from 'next/link';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { guestHeaders, setGuestToken } from '@/lib/guest';
import { FEATURES } from '@/lib/features';
import { trackTasteBuilderEvent } from '@/lib/tasteBuilderEvents';
import { productHref } from '@/lib/productHref';
import HookahReadySetsBlock, { type HookahReadySet } from '@/components/shop/HookahReadySetsBlock';
import { TASTE_RESULTS_CHANGED_EVENT } from '@/lib/taste';

type Answer = string | string[];
type Answers = Record<string, Answer>;
type TestOption = { value: string; label_fa: string };
type TestQuestion = {
  key: string;
  dimension_key: string;
  label_fa: string;
  answer_kind: 'single' | 'multiple';
  allow_unsure: boolean;
  help_fa: string;
  branch?: Record<string, unknown>;
  options: TestOption[];
};
type TasteTest = {
  key: string;
  title_fa: string;
  description_fa: string;
  questions: TestQuestion[];
  prefill_answers: Record<string, Answer>;
};
type ProfileLine = { question_key: string; question_fa: string; value: string; label_fa: string };
type TasteProduct = {
  id: number;
  name_fa: string;
  slug?: string | null;
  image_path?: string | null;
  price_toman?: number | null;
  available: number;
  reasons: string[];
};
type RecommendationGroup = { dimension_key: string; items: TasteProduct[] };
type TypeRanking = { test_type_key: string; label_fa: string; score: number; reasons: string[] };
type EngineSnapshot = {
  type_rankings: TypeRanking[];
  recommendations: {
    configured?: boolean;
    by_dimension: RecommendationGroup[];
    by_type?: { test_type_key: string; by_dimension: RecommendationGroup[] }[];
  };
};
type TasteResult = {
  id?: number;
  test_key: string;
  answers: Answers;
  profile: Record<string, ProfileLine[]>;
  recommendations: EngineSnapshot;
  guest_token?: string;
};

const dimensionLabels: Record<string, string> = {
  flavor_family: 'خانوادهٔ طعم', flavor_notes: 'نت‌های طعم', strength: 'قدرت',
  session: 'سبک مصرف', social: 'سبک مصرف', intensity: 'شدت', convenience: 'سهولت',
  ritual: 'آیین مصرف', format: 'فرمت', budget: 'بودجه',
};

function errorText(value: unknown): string {
  return value instanceof Error && value.message ? value.message : 'دریافت اطلاعات انجام نشد؛ دوباره تلاش کنید.';
}

function answerLabel(question: TestQuestion, answer: Answer | undefined): string {
  if (answer === undefined) return 'پاسخی ثبت نشده';
  const values = Array.isArray(answer) ? answer : [answer];
  return values.map((value) => value === 'unsure'
    ? 'مطمئن نیستم'
    : question.options.find((option) => option.value === value)?.label_fa || value).join('، ');
}

function selectType(answers: Answers, rankings: TypeRanking[], questionKey?: string): string | null {
  const chosen = questionKey ? answers[questionKey] : undefined;
  if (typeof chosen === 'string' && chosen !== 'unsure') return chosen;
  const ranked = rankings.find((row) => row.score > 0);
  return ranked?.test_type_key || null;
}

const specializedCategories: Record<string, { slug: string; label: string }> = {
  pipe: { slug: 'pipe-tobacco', label: 'پیپ و توتون' },
  vape: { slug: 'vape', label: 'ویپ و پاد' },
  cigarette: { slug: 'cigarette', label: 'سیگار' },
};

function specializedShopHref(testKey: string, groups: RecommendationGroup[]): string {
  const category = specializedCategories[testKey];
  if (!category) return '/shop';
  const productIds = [...new Set(groups.flatMap((group) => group.items.map((item) => item.id)))].slice(0, 200);
  const query = new URLSearchParams({ category_slug: category.slug });
  if (productIds.length) query.set('product_ids', productIds.join(','));
  return `/shop?${query.toString()}`;
}

function TasteProductCard({ item }: { item: TasteProduct }) {
  return (
    <article className="taste-product">
      <div className="taste-product-main">
        {item.image_path && <img src={item.image_path} alt="" loading="lazy" width={72} height={72} />}
        <div>
          <Link className="taste-product-name" href={productHref(item)}>{item.name_fa}</Link>
          {item.price_toman != null && item.price_toman > 0
            ? <p className="muted">از {formatToman(item.price_toman)} تومان</p>
            : <p className="muted">قیمت در صفحهٔ کالا نمایش داده می‌شود.</p>}
          <p className="taste-product-stock">موجود: {formatToman(item.available)}</p>
        </div>
      </div>
      {!!item.reasons?.length && <p className="taste-reasons">{item.reasons.join('، ')}</p>}
    </article>
  );
}

function ProductGroups({ groups }: { groups: RecommendationGroup[] }) {
  const visible = groups.filter((group) => group.items?.length);
  if (!visible.length) {
    return <p className="taste-honest-note">با برچسب‌ها و موجودی فعلی، پیشنهاد قابل اتکایی برای این بخش نداریم.</p>;
  }
  return <div className="taste-groups">
    {visible.map((group) => (
      <section key={group.dimension_key} className="taste-group">
        <h4>{dimensionLabels[group.dimension_key] || 'پیشنهادها'}</h4>
        <div className="taste-product-list">{group.items.map((item) => <TasteProductCard key={item.id} item={item} />)}</div>
      </section>
    ))}
  </div>;
}

export default function TasteTestRunner({ testKey = 'general' }: { testKey?: string }) {
  const startEventTestRef = useRef('');
  const [test, setTest] = useState<TasteTest | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [result, setResult] = useState<TasteResult | null>(null);
  const [step, setStep] = useState(0);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [refreshingQuestions, setRefreshingQuestions] = useState(false);
  const [error, setError] = useState('');
  const [editingQuestionKey, setEditingQuestionKey] = useState<string | null>(null);
  const [readySets, setReadySets] = useState<HookahReadySet[]>([]);
  const [readySetsLoading, setReadySetsLoading] = useState(false);
  const [readySetsError, setReadySetsError] = useState('');

  const questions = test?.questions || [];
  const question = questions[step];
  const typeQuestionKey = questions.find((row) => row.key === 'type' || row.dimension_key === 'type')?.key;
  const rankings = result?.recommendations?.type_rankings || [];
  const suggestions = result?.recommendations?.recommendations;
  const rankedTypes = useMemo(() => rankings.filter((row) => row.score > 0).slice(0, 4), [rankings]);
  const preferredType = selectType(result?.answers || answers, rankings, typeQuestionKey);
  const selectedTypeLabel = rankedTypes.find((row) => row.test_type_key === preferredType)?.label_fa
    || questions.find((row) => row.key === typeQuestionKey)?.options.find((option) => option.value === preferredType)?.label_fa
    || preferredType;

  useEffect(() => {
    let cancelled = false;
    async function load() {
      if (!FEATURES.tasteTest) {
        setLoading(false);
        setError('این بخش در حال حاضر در دسترس نیست.');
        return;
      }
      setLoading(true);
      setError('');
      try {
        const [initial, saved] = await Promise.all([
          api<TasteTest>(`/catalog/taste/tests/${encodeURIComponent(testKey)}`, { headers: guestHeaders() }),
          api<TasteResult[]>('/catalog/taste/me/results', { headers: guestHeaders() }),
        ]);
        const previous = Array.isArray(saved) ? saved.find((row) => row.test_key === testKey) : undefined;
        const inheritedAnswers = Object.fromEntries(initial.questions
          .filter((row) => initial.prefill_answers?.[row.dimension_key] !== undefined)
          .map((row) => [row.key, initial.prefill_answers[row.dimension_key]]));
        const initialAnswers = { ...inheritedAnswers, ...(previous?.answers || {}) };
        const detail = await api<TasteTest>(`/catalog/taste/tests/${encodeURIComponent(testKey)}/questions`, {
          method: 'POST', headers: guestHeaders(), body: JSON.stringify({ answers: initialAnswers }),
        });
        if (cancelled) return;
        setTest(detail);
        setAnswers(initialAnswers);
        setResult(previous || null);
        if (startEventTestRef.current !== testKey) {
          startEventTestRef.current = testKey;
          trackTasteBuilderEvent({ event: 'taste_start', test_key: testKey, entry_key: 'test_page' });
        }
      } catch (loadError) {
        if (!cancelled) setError(errorText(loadError));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => { cancelled = true; };
  }, [testKey]);

  useEffect(() => {
    if (testKey !== 'hookah' || !result || !FEATURES.hookahBuilder) {
      setReadySets([]);
      setReadySetsError('');
      setReadySetsLoading(false);
      return;
    }
    let cancelled = false;
    setReadySets([]);
    setReadySetsLoading(true);
    setReadySetsError('');
    api<HookahReadySet[]>('/catalog/hookah-builder/ready-sets', { auth: false })
      .then((rows) => { if (!cancelled) setReadySets(Array.isArray(rows) ? rows : []); })
      .catch((loadError) => { if (!cancelled) setReadySetsError(errorText(loadError)); })
      .finally(() => { if (!cancelled) setReadySetsLoading(false); });
    return () => { cancelled = true; };
  }, [testKey, result?.id]);

  function chooseFor(row: TestQuestion, value: string) {
    trackTasteBuilderEvent({ event: 'answer', test_key: testKey, question_key: row.key });
    let nextAnswers: Answers;
    if (row.answer_kind === 'single') {
      nextAnswers = { ...answers, [row.key]: value };
    } else {
      const current = answers[row.key];
      const selected = Array.isArray(current) ? current : typeof current === 'string' ? [current] : [];
      if (value === 'unsure') {
        nextAnswers = { ...answers, [row.key]: selected.includes('unsure') ? [] : ['unsure'] };
      } else {
        const withoutUnsure = selected.filter((item) => item !== 'unsure');
        const next = withoutUnsure.includes(value) ? withoutUnsure.filter((item) => item !== value) : [...withoutUnsure, value];
        nextAnswers = { ...answers, [row.key]: next };
      }
    }
    setAnswers(nextAnswers);
    if (row.key === 'type') void refreshBranchQuestions(nextAnswers, row.key);
  }

  async function refreshBranchQuestions(nextAnswers: Answers, activeQuestionKey: string) {
    if (!test) return;
    setRefreshingQuestions(true);
    setError('');
    try {
      const updated = await api<TasteTest>(`/catalog/taste/tests/${encodeURIComponent(testKey)}/questions`, {
        method: 'POST', headers: guestHeaders(), body: JSON.stringify({ answers: nextAnswers }),
      });
      const visibleKeys = new Set(updated.questions.map((row) => row.key));
      const visibleAnswers = { ...nextAnswers };
      for (const row of test.questions) {
        if (row.branch && Object.keys(row.branch).length > 0 && !visibleKeys.has(row.key)) delete visibleAnswers[row.key];
      }
      setTest(updated);
      setAnswers(visibleAnswers);
      const activeIndex = updated.questions.findIndex((row) => row.key === activeQuestionKey);
      if (activeIndex >= 0) setStep(activeIndex);
    } catch (loadError) {
      setError(errorText(loadError));
    } finally {
      setRefreshingQuestions(false);
    }
  }

  function choose(value: string) {
    if (question) chooseFor(question, value);
  }

  function hasAnswer(row: TestQuestion): boolean {
    const value = answers[row.key];
    return Array.isArray(value) ? value.length > 0 : typeof value === 'string' && value.length > 0;
  }

  async function submit() {
    if (!test) return;
    setSubmitting(true);
    setError('');
    try {
      const saved = await api<TasteResult>(`/catalog/taste/tests/${encodeURIComponent(testKey)}/result`, {
        method: 'POST', headers: guestHeaders(), body: JSON.stringify({ answers }),
      });
      if (saved.guest_token) {
        try { setGuestToken(saved.guest_token); } catch { /* the server result remains available in this view */ }
      }
      setAnswers(saved.answers || answers);
      setResult(saved);
      trackTasteBuilderEvent({ event: 'result', test_key: testKey });
      if (typeof window !== 'undefined') window.dispatchEvent(new Event(TASTE_RESULTS_CHANGED_EVENT));
      setStep(0);
      setEditingQuestionKey(null);
    } catch (saveError) {
      setError(errorText(saveError));
    } finally {
      setSubmitting(false);
    }
  }

  function startAgain() {
    trackTasteBuilderEvent({ event: 'retake', test_key: testKey });
    setStep(0);
    setError('');
    setEditingQuestionKey(null);
    setResult(null);
  }

  function editAnswer(row: TestQuestion) {
    setAnswers(result?.answers || answers);
    setError('');
    setEditingQuestionKey(row.key);
  }

  if (loading) return <section className="taste-page"><div className="taste-panel" aria-live="polite">در حال آماده‌سازی تست…</div></section>;

  if (error && !test) return <section className="taste-page">
    <header className="taste-heading"><p className="taste-eyebrow">راهنمای انتخاب</p><h1>تست طعم‌شناسی</h1></header>
    <p className="taste-error" role="alert">{error}</p>
  </section>;

  if (!test) return null;

  if (result) {
    const profileLines = Object.values(result.profile || {}).flat();
    const profileRows = [...new Map(profileLines.map((line) => [line.question_key, line])).values()];
    const typeAnswer = typeQuestionKey ? result.answers[typeQuestionKey] : undefined;
    const flavorQuestion = questions.find((row) => row.dimension_key === 'flavor_family' || row.dimension_key === 'flavor_notes');
    const flavorAnswer = flavorQuestion ? result.answers[flavorQuestion.key] : undefined;
    const flavorValue = (Array.isArray(flavorAnswer) ? flavorAnswer : typeof flavorAnswer === 'string' ? [flavorAnswer] : [])
      .find((value) => value !== 'unsure') || '';
    const flavorLabel = flavorValue ? flavorQuestion?.options.find((option) => option.value === flavorValue)?.label_fa || flavorValue : '';
    const builderQuery = new URLSearchParams();
    if (flavorValue) builderQuery.set('flavor', flavorValue);
    if (flavorLabel) builderQuery.set('flavor_label', flavorLabel);
    const builderQueryString = builderQuery.toString();
    const builderHref = `/hookah-builder${builderQueryString ? `?${builderQueryString}` : ''}`;
    const recommendedProducts = (suggestions?.by_dimension || []).flatMap((group) => group.items);
    const specializedCategory = specializedCategories[testKey];
    return <section className="taste-page">
      <header className="taste-heading">
        <p className="taste-eyebrow">{test.title_fa}</p>
        <h1>پروفایل شما</h1>
        <p>این پیشنهادها بر اساس پاسخ‌های شما، برچسب‌های ثبت‌شده و موجودی فروشگاه آماده شده‌اند.</p>
      </header>
      <section className="taste-panel taste-result-panel" aria-live="polite">
        <div className="taste-result-heading">
          <h2>پاسخ‌های شما</h2>
          <button type="button" className="btn sm secondary" onClick={startAgain}>انجام دوباره</button>
        </div>
        {profileRows.length > 0 ? <ul className="taste-profile-list">
          {profileRows.map((line) => {
            const row = questions.find((item) => item.key === line.question_key);
            const editing = row?.key === editingQuestionKey;
            const answer = row ? answers[row.key] : undefined;
            const answerValues = Array.isArray(answer) ? answer : typeof answer === 'string' ? [answer] : [];
            return <li key={line.question_key} className={editing ? 'is-editing' : ''}>
              <span><strong>{line.question_fa}</strong><small>{row ? answerLabel(row, editing ? answers[row.key] : result.answers[row.key]) : line.label_fa}</small></span>
              {row && !editing && <button type="button" className="taste-edit" onClick={() => editAnswer(row)}>تغییر پاسخ</button>}
              {row && editing && <div className="taste-inline-editor">
                <div className="taste-options" role="group" aria-label={row.label_fa}>
                  {row.options.map((option) => {
                    const active = answerValues.includes(option.value);
                    return <button key={option.value} type="button" className={`taste-option${active ? ' active' : ''}`}
                      aria-pressed={active} disabled={refreshingQuestions} onClick={() => chooseFor(row, option.value)}>
                      <span>{option.label_fa}</span>{active && <span aria-hidden="true">✓</span>}
                    </button>;
                  })}
                  {row.allow_unsure && <button type="button" className={`taste-option taste-unsure${answerValues.includes('unsure') ? ' active' : ''}`}
                    aria-pressed={answerValues.includes('unsure')} disabled={refreshingQuestions} onClick={() => chooseFor(row, 'unsure')}>
                    <span>مطمئن نیستم</span>{answerValues.includes('unsure') && <span aria-hidden="true">✓</span>}
                  </button>}
                </div>
                <div className="taste-actions">
                  <button type="button" className="btn" disabled={submitting || !hasAnswer(row)} onClick={submit}>
                    {submitting ? 'در حال به‌روزرسانی…' : 'ثبت پاسخ و به‌روزرسانی پیشنهادها'}
                  </button>
                  <button type="button" className="btn secondary" disabled={submitting} onClick={() => {
                    setAnswers(result.answers);
                    setEditingQuestionKey(null);
                  }}>انصراف</button>
                </div>
              </div>}
            </li>;
          })}
        </ul> : <p className="taste-honest-note">پاسخی برای نمایش پروفایل ثبت نشده است.</p>}
      </section>

      <section className="taste-panel">
        <h2>پیشنهاد به تفکیک عامل</h2>
        <ProductGroups groups={suggestions?.by_dimension || []} />
      </section>

      {testKey === 'hookah' && FEATURES.hookahBuilder && <section className="taste-panel taste-hookah-actions">
        {readySetsLoading && <p role="status">در حال بررسی ست‌های آمادهٔ قلیان…</p>}
        {readySetsError && <p className="taste-error" role="alert">ست‌های آماده دریافت نشدند؛ می‌توانید از ست‌ساز ادامه دهید.</p>}
        {!readySetsLoading && !readySetsError && !readySets.length && <p className="taste-honest-note">ست آماده‌ای برای نمایش پیدا نشد؛ می‌توانید یک ست تازه بسازید.</p>}
        {readySets.length > 0 && <HookahReadySetsBlock sets={readySets.slice(0, 3)} />}
        <div className="taste-actions">
          <Link className="btn" href={builderHref}>{flavorLabel ? `ساخت ست با طعم پیشنهادی ${flavorLabel}` : 'ساخت ست قلیان'}</Link>
        </div>
      </section>}

      {specializedCategory && <section className="taste-panel taste-specialized-actions">
        <h2>ادامهٔ پیشنهادها در دستهٔ {specializedCategory.label}</h2>
        <p>{recommendedProducts.length ? 'فهرست دقیقاً به کالاهای پیشنهادی همین نتیجه محدود می‌شود.' : 'برای این پاسخ‌ها کالای پیشنهادیِ موجودی پیدا نشد؛ می‌توانید همهٔ کالاهای این دسته را ببینید.'}</p>
        <Link className="btn secondary" href={specializedShopHref(testKey, suggestions?.by_dimension || [])}>{recommendedProducts.length ? 'دیدن کالاهای پیشنهادی' : `دیدن دستهٔ ${specializedCategory.label}`}</Link>
      </section>}

      <section className="taste-panel">
        <h2>مناسب‌ترین نوع</h2>
        {rankedTypes.length > 0 ? <ol className="taste-type-rankings">
          {rankedTypes.map((row) => {
            const typeProducts = suggestions?.by_type?.find((item) => item.test_type_key === row.test_type_key)?.by_dimension || [];
            return <li key={row.test_type_key} className={row.test_type_key === preferredType ? 'selected' : ''}>
              <div className="taste-type-ranking-content">
                <div className="taste-type-ranking-head">
                  <div><strong>{row.label_fa}</strong><small>{row.reasons?.length ? row.reasons.join('، ') : 'بر پایهٔ پاسخ‌های ثبت‌شده'}</small></div>
                  {row.test_type_key === preferredType && <span className="taste-selected-badge">مناسب‌ترین</span>}
                </div>
                <ProductGroups groups={typeProducts} />
              </div>
            </li>;
          })}
        </ol> : <p className="taste-honest-note">با اطلاعات و برچسب‌های فعلی فروشگاه، رتبه‌بندی نوع هنوز آماده نیست.</p>}
        {preferredType && selectedTypeLabel && <div className="taste-type-cta">
          <p>{typeof typeAnswer === 'string' && typeAnswer !== 'unsure'
            ? <>نوع انتخاب‌شدهٔ شما: <strong>{selectedTypeLabel}</strong></>
            : <>پیشنهاد نوع: <strong>{selectedTypeLabel}</strong></>}</p>
          <div className="taste-actions">
            <Link className="btn secondary" href={`/taste-test/${encodeURIComponent(preferredType)}`} onClick={() => trackTasteBuilderEvent({ event: 'to_specialized', test_key: testKey })}>تست تخصصی {selectedTypeLabel}</Link>
            {preferredType === 'hookah' && FEATURES.hookahBuilder && <Link className="btn" href="/hookah-builder" onClick={() => trackTasteBuilderEvent({ event: 'to_builder', test_key: testKey })}>ساخت ست قلیان</Link>}
          </div>
        </div>}
        {error && <p className="taste-error" role="alert">{error}</p>}
      </section>
    </section>;
  }

  const selected = question ? answers[question.key] : undefined;
  const selectedValues = Array.isArray(selected) ? selected : typeof selected === 'string' ? [selected] : [];
  const stepCount = questions.length;

  return <section className="taste-page">
    <header className="taste-heading">
      <p className="taste-eyebrow">راهنمای انتخاب</p>
      <h1>{test.title_fa}</h1>
      <p>{test.description_fa || 'چند پاسخ کوتاه بدهید تا پروفایل و پیشنهادهای موجود را ببینید.'}</p>
      {testKey === 'general' && <p className="taste-flow-note">ابتدا نوع، بعد سبک مصرف، سپس طعم</p>}
    </header>

    <section className="taste-panel" aria-labelledby="taste-question-title">
      {stepCount > 0 && question ? <>
        <div className="taste-progress-head">
          <span>مرحلهٔ {formatToman(step + 1)} از {formatToman(stepCount)}</span>
          <span>{formatToman(Math.round(((step + 1) / stepCount) * 100))}٪</span>
        </div>
        <progress className="taste-progress" max={stepCount} value={step + 1} aria-label={`مرحلهٔ ${step + 1} از ${stepCount}`} />
        <h2 id="taste-question-title">{question.label_fa}</h2>
        {question.help_fa ? <details className="taste-why">
          <summary>چرا می‌پرسیم؟</summary><p>{question.help_fa}</p>
        </details> : <details className="taste-why">
          <summary>چرا می‌پرسیم؟</summary><p>پاسخ شما کمک می‌کند پیشنهادها به سلیقهٔ شما نزدیک‌تر باشند.</p>
        </details>}

        <div className="taste-options" role={question.answer_kind === 'multiple' ? 'group' : 'group'} aria-label={question.label_fa}>
          {question.options.map((option) => {
            const active = selectedValues.includes(option.value);
            return <button key={option.value} type="button" className={`taste-option${active ? ' active' : ''}`}
              aria-pressed={active} disabled={refreshingQuestions} onClick={() => choose(option.value)}>
              <span>{option.label_fa}</span>{active && <span aria-hidden="true">✓</span>}
            </button>;
          })}
          {question.allow_unsure && <button type="button" className={`taste-option taste-unsure${selectedValues.includes('unsure') ? ' active' : ''}`}
            aria-pressed={selectedValues.includes('unsure')} disabled={refreshingQuestions} onClick={() => choose('unsure')}>
            <span>مطمئن نیستم</span>{selectedValues.includes('unsure') && <span aria-hidden="true">✓</span>}
          </button>}
        </div>
        {testKey === 'general' && question.key === typeQuestionKey && selectedValues.includes('unsure') && <p className="taste-prefill-note">
          پاسخ نوع را بعد از چند سؤال سبک و سلیقه، بر پایهٔ انتخاب‌هایتان پیشنهاد می‌کنیم.
        </p>}
        {test.prefill_answers?.[question.dimension_key] !== undefined &&
          JSON.stringify(selected) === JSON.stringify(test.prefill_answers[question.dimension_key]) &&
          <p className="taste-prefill-note">این پاسخ از یک تست قبلی پیش‌انتخاب شده است؛ می‌توانید آن را تغییر دهید.</p>}
        {question.options.length === 0 && <p className="taste-honest-note">گزینه‌های این بخش هنوز از واژگان واقعی فروشگاه تکمیل نشده‌اند.</p>}
        {test.prefill_answers && Object.keys(test.prefill_answers).length > 0 && step === 0 &&
          <p className="taste-prefill-note">پاسخ‌های مشترک پیش‌انتخاب شده‌اند و پرسش‌ها همچنان قابل‌ویرایش هستند.</p>}
      </> : <>
        <h2>پاسخ‌های قبلی کافی است</h2>
        <p>پرسش تکراری برای این تست باقی نمانده؛ می‌توانید نتیجه را ببینید.</p>
      </>}

      {error && <p className="taste-error" role="alert">{error}</p>}
      <div className="taste-actions taste-step-actions">
        {step > 0 ? <button type="button" className="btn secondary" onClick={() => setStep((value) => Math.max(0, value - 1))}>مرحلهٔ قبل</button>
          : <Link className="btn secondary" href="/shop">بازگشت به فروشگاه</Link>}
        {stepCount > 0 && step < stepCount - 1
          ? <button type="button" className="btn" disabled={refreshingQuestions || !question || !hasAnswer(question)} onClick={() => setStep((value) => Math.min(stepCount - 1, value + 1))}>مرحلهٔ بعد</button>
          : <button type="button" className="btn" disabled={refreshingQuestions || submitting || (stepCount > 0 && (!question || !hasAnswer(question)))} onClick={submit}>
            {submitting ? 'در حال آماده‌سازی…' : 'دیدن نتیجه'}
          </button>}
      </div>
    </section>
  </section>;
}
