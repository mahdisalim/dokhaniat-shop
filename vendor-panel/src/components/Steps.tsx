const STEPS = ['ساخت حساب کاربری', 'تکمیل اطلاعات و مدارک', 'بررسی مدیر', 'شروع فروش'];

/** Onboarding progress: 0 = account, 1 = wizard, 2 = admin review, 3 = selling. */
export default function Steps({ current }: { current: 0 | 1 | 2 | 3 }) {
  return (
    <ol className="vp-steps" aria-label="مراحل ثبت‌نام فروشنده">
      {STEPS.map((s, i) => (
        <li key={s} className={i < current ? 'done' : i === current ? 'current' : ''} aria-current={i === current ? 'step' : undefined}>{s}</li>
      ))}
    </ol>
  );
}
