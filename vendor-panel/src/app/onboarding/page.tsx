'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError, getAuth, vapi } from '@/lib/api';
import Msg from '@/components/Msg';
import Steps from '@/components/Steps';
import { Loading } from '@/components/States';
import { FinanceStep, IdentityStep, LicensesStep, OperationsStep, ReviewStep, StoreStep } from '@/components/onboarding/Steps';
import { Onboarding, SECTION_KEYS, SectionKey } from '@/components/onboarding/types';

type StepKey = SectionKey | 'review';
const ORDER: StepKey[] = [...SECTION_KEYS, 'review'];
const TITLES: Record<StepKey, string> = {
  identity: 'هویت', store: 'فروشگاه', licenses: 'مجوزها و مدارک', finance: 'اطلاعات مالی', operations: 'شیوهٔ فروش و ارسال', review: 'بازبینی و ارسال',
};
const HINTS: Record<StepKey, string> = {
  identity: 'مشخصات صاحب فروشگاه (حقیقی یا حقوقی).',
  store: 'اطلاعاتی که خریداران می‌بینند و نشانی انبار.',
  licenses: 'مجوزهای لازم برای فروش با تاریخ انقضا و فایل.',
  finance: 'حساب بانکی برای تسویهٔ فروش.',
  operations: 'خرده/عمده، روش‌های تحویل و محدودهٔ ارسال.',
  review: 'بررسی نهایی و ارسال برای تأیید.',
};

function Banner({ st }: { st: Onboarding }) {
  const p = st.profile;
  if (p.status === 'draft') return <div className="vp-banner">اطلاعات را در ۵ مرحله کامل کنید؛ هر مرحله جداگانه ذخیره می‌شود و می‌توانید بعداً ادامه دهید.</div>;
  if (p.status === 'submitted') return <div className="vp-banner info" role="status"><b>درخواست شما در حال بررسی است.</b> نتیجه را با پیامک/ایمیل اطلاع می‌دهیم.</div>;
  if (p.status === 'needs_changes') return <div className="vp-banner warn" role="alert"><b>چند مورد نیاز به اصلاح دارد.</b> {p.admin_note} موارد مشخص‌شده را اصلاح و دوباره ارسال کنید.</div>;
  if (p.status === 'approved' && !st.can_sell) return <div className="vp-banner bad" role="alert"><b>فروش متوقف است.</b> {st.selling_blocked_fa || 'مجوز معتبر الزامی ندارید.'} مجوز تمدیدشده را در بخش مجوزها ثبت کنید.</div>;
  if (p.status === 'approved') return <div className="vp-banner ok" role="status"><b>فروشگاه شما فعال است.</b> برای تمدید مجوزها یا تغییر اطلاعات فروشگاه از همین صفحه استفاده کنید. <Link href="/">رفتن به داشبورد</Link></div>;
  if (p.status === 'rejected') return <div className="vp-banner bad" role="alert"><b>درخواست رد شد.</b> {p.admin_note} برای پیگیری با پشتیبانی تماس بگیرید.</div>;
  return <div className="vp-banner bad" role="alert"><b>فروشگاه تعلیق است.</b> {p.admin_note} برای پیگیری با پشتیبانی تماس بگیرید.</div>;
}

export default function OnboardingPage() {
  const router = useRouter();
  const [st, setSt] = useState<Onboarding | null>(null);
  const [err, setErr] = useState('');
  const [step, setStep] = useState<StepKey>('identity');

  const go = useCallback((k: StepKey, scroll = true) => {
    setStep(k);
    if (typeof window !== 'undefined') {
      window.history.replaceState(null, '', `/onboarding?step=${k}`);
      if (scroll) document.getElementById('ob-step')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, []);

  useEffect(() => {
    if (!getAuth()) { router.replace('/login'); return; }
    vapi<Onboarding>('/me/onboarding').then((s) => {
      setSt(s);
      const q = new URLSearchParams(window.location.search).get('step') as StepKey | null;
      if (q && ORDER.includes(q)) { setStep(q); return; }
      // resume: first rejected section, else first incomplete one, else review
      const keys = SECTION_KEYS;
      const first = keys.find((k) => s.sections[k].review === 'rejected' && s.sections[k].editable)
        || keys.find((k) => !s.sections[k].complete && s.sections[k].editable);
      setStep(first || 'review');
    }).catch((e: ApiError) => {
      if (e.status === 401) router.replace('/login');
      else if (e.status === 404) router.replace('/apply');
      else setErr(e.message);
    });
  }, [router]);

  if (!st) return <><Msg kind="err" text={err} /><Loading rows={4} /></>;
  const p = st.profile;
  const idx = ORDER.indexOf(step);
  const next = () => go(ORDER[Math.min(idx + 1, ORDER.length - 1)]);
  const macro = p.status === 'approved' ? 3 : p.status === 'submitted' ? 2 : 1;
  const props = { st, onState: setSt, onNext: next };
  const mark = (k: StepKey) => {
    if (k === 'review') return p.status === 'submitted' || p.status === 'approved' ? 'done' : '';
    const s = st.sections[k];
    if (s.review === 'rejected') return 'bad';
    if (s.review === 'approved' || s.complete) return 'done';
    return '';
  };
  return (
    <div className="stack ob">
      <Steps current={macro as 0 | 1 | 2 | 3} />
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>{p.status === 'approved' ? 'فروشگاه من' : 'وضعیت فروشگاه'}</h1>
        <span className={`vp-pill ${p.status}`}>{p.status_fa}</span>
      </div>
      <Banner st={st} />
      {p.status === 'approved' && (
          <nav className="row" aria-label="مدیریت فروشگاه">
            <Link className="btn secondary sm" href="/delivery">روش‌های ارسال</Link>
            <Link className="btn secondary sm" href="/settings">تنظیمات اعلان‌ها</Link>
          </nav>
      )}
      <nav aria-label="مراحل تکمیل اطلاعات">
        <ol className="ob-steps">
          {ORDER.map((k, i) => (
            <li key={k} className={`${mark(k)} ${k === step ? 'current' : ''}`}>
              <button type="button" onClick={() => go(k, false)} aria-current={k === step ? 'step' : undefined}>
                <span className="ob-dot" aria-hidden="true">{mark(k) === 'done' ? '✓' : mark(k) === 'bad' ? '!' : (i + 1).toLocaleString('fa-IR')}</span>
                <span className="ob-label">{TITLES[k]}</span>
                <span className="sr-only">{mark(k) === 'done' ? ' (کامل)' : mark(k) === 'bad' ? ' (نیاز به اصلاح)' : ''}</span>
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <section id="ob-step" className="card stack" aria-labelledby="ob-title">
        <div>
          <h2 id="ob-title" style={{ margin: 0, fontSize: '1.15rem' }}>{(idx + 1).toLocaleString('fa-IR')}. {TITLES[step]}</h2>
          <small className="muted">{HINTS[step]}</small>
        </div>
        {step === 'identity' && <IdentityStep key={`i${p.review_round}${p.status}`} {...props} />}
        {step === 'store' && <StoreStep key={`s${p.review_round}${p.status}`} {...props} />}
        {step === 'licenses' && <LicensesStep {...props} />}
        {step === 'finance' && <FinanceStep key={`f${p.review_round}${p.status}`} {...props} />}
        {step === 'operations' && <OperationsStep key={`o${p.review_round}${p.status}`} {...props} />}
        {step === 'review' && <ReviewStep {...props} go={(k) => go(k)} />}
        {idx > 0 && <div><button type="button" className="btn ghost sm" onClick={() => go(ORDER[idx - 1])}>→ مرحلهٔ قبل</button></div>}
      </section>
    </div>
  );
}
