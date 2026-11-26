const STEPS = ['ساخت حساب کاربری', 'اطلاعات فروشگاه', 'بررسی و تأیید مدیر'];

/** Onboarding progress: 0 = account, 1 = application, 2 = waiting for approval. */
export default function Steps({ current }: { current: 0 | 1 | 2 }) {
  return (
    <ol className="vp-steps" aria-label="مراحل ثبت‌نام فروشنده">
      {STEPS.map((s, i) => (
        <li key={s} className={i < current ? 'done' : i === current ? 'current' : ''} aria-current={i === current ? 'step' : undefined}>{s}</li>
      ))}
    </ol>
  );
}
