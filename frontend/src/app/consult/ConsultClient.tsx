'use client';
import { BRAND, bk } from '@/lib/brand';
import Link from 'next/link';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, ApiError, ensureAccessToken, validateSession, SESSION_EXPIRED_FA } from '@/lib/api';
import { loginPath } from '@/lib/loginRequired';
import { getGuestToken } from '@/lib/guest';
import SectionIcon from '@/components/sections/SectionIcon';
import { BUILDER_HREF } from '@/lib/sections';
import { storefrontName, toAsciiDigits, toFaDigits } from '@/lib/display';
import { FEATURES } from '@/lib/features';

type Opt = { value: string; label_fa: string };
type Field = {
  key: string; kind: 'select' | 'multi' | 'number' | 'text'; label_fa: string; required?: boolean;
  options?: Opt[]; min?: number; max?: number; max_len?: number; placeholder_fa?: string;
};
type TypeDef = { key: string; label_fa: string; intro_fa: string; auto_package?: boolean; steps: { title_fa: string; fields: Field[] }[] };

const TYPE_ICON: Record<string, string> = {
  smart_home: 'home', bms: 'dashboard', hotel: 'hotel', building: 'switch', smart_lock: 'lock',
  industrial: 'factory', solar: 'sun', general: 'default',
};
const PHONE_RE = /^(\+98|0098|98|0)?9\d{9}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/;
const DRAFT_KEY = bk('consult_draft');
const DRAFT_TTL_MS = 24 * 60 * 60 * 1000;

type Contact = { contact_name: string; phone: string; email: string; note_fa: string; preferred_visit_jalali: string };
type ConsultDraft = { typeKey: string; step: number; details: Record<string, unknown>; contact: Contact; from: string; savedAt: number };

function emptyContact(): Contact {
  return { contact_name: '', phone: '', email: '', note_fa: '', preferred_visit_jalali: '' };
}

function readConsultDraft(): ConsultDraft | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    const d = JSON.parse(raw) as ConsultDraft;
    if (!d || typeof d !== 'object' || !d.typeKey) return null;
    if (typeof d.savedAt !== 'number' || Date.now() - d.savedAt > DRAFT_TTL_MS) return null;
    return d;
  } catch {
    return null;
  }
}

function writeConsultDraft(d: ConsultDraft) {
  try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ ...d, savedAt: Date.now() })); } catch { /* quota */ }
}

function clearConsultDraft() {
  try { sessionStorage.removeItem(DRAFT_KEY); } catch { /* ignore */ }
}


function consultReturnPath(sp: URLSearchParams, opts?: { type?: string; from?: string }): string {
  const qs = new URLSearchParams();
  const type = (opts?.type || sp.get('type') || '').trim();
  const from = (opts?.from ?? (sp.get('from') || '')).slice(0, 128);
  const products = (sp.get('products') || '').trim();
  if (type) qs.set('type', type);
  if (from) qs.set('from', from);
  if (products) qs.set('products', products);
  const s = qs.toString();
  return s ? `/consult?${s}` : '/consult';
}

function parseProductIds(raw: string | null): number[] {
  if (!raw) return [];
  const out: number[] = [];
  for (const part of raw.split(',')) {
    const n = Number(part.trim());
    if (Number.isInteger(n) && n > 0 && !out.includes(n)) out.push(n);
  }
  return out.slice(0, 12);
}

export default function ConsultClient() {
  const sp = useSearchParams();
  const router = useRouter();
  const initialType = sp.get('type') || '';
  const from = (sp.get('from') || '').slice(0, 128);
  const [types, setTypes] = useState<TypeDef[] | null>(null);
  const [loadErr, setLoadErr] = useState('');
  const [typeKey, setTypeKey] = useState(initialType);
  const [step, setStep] = useState(0); // 0..steps.length (last = contact)
  const [details, setDetails] = useState<Record<string, unknown>>({});
  const [contact, setContact] = useState<Contact>(emptyContact());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [done, setDone] = useState<{ id: number } | null>(null);
  const [serverErr, setServerErr] = useState('');
  const [hp, setHp] = useState('');
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) {
        router.replace(loginPath(consultReturnPath(sp), 'consult'));
        return;
      }
      const draft = readConsultDraft();
      const urlType = sp.get('type') || '';
      if (draft && !(urlType && draft.typeKey !== urlType)) {
        setTypeKey(draft.typeKey);
        setStep(draft.step);
        setDetails(draft.details || {});
        setContact({ ...emptyContact(), ...(draft.contact || {}) });
      }
      const ids = parseProductIds(sp.get('products'));
      if (!ids.length) return;
      try {
        const prods = await api<{ id: number; name_fa: string; sku?: string }[]>(
          `/catalog/products/batch?ids=${ids.join(',')}`,
          { auth: false },
        );
        if (cancelled || !prods?.length) return;
        const summary = prods.map((x) => ({ id: x.id, sku: x.sku || '', name_fa: storefrontName(x.name_fa) }));
        const lines = summary.map((x) => `• ${x.name_fa}${x.sku ? ` (${x.sku})` : ''}`);
        const prefill = `استعلام این مجموعه:\n${lines.join('\n')}`;
        setDetails((d) => (d.interested_products ? d : { ...d, interested_products: summary }));
        setContact((c) => (c.note_fa.trim() ? c : { ...c, note_fa: prefill }));
      } catch { /* ignore prefill errors */ }
    })();
    return () => { cancelled = true; };
  }, [router, sp]);

  useEffect(() => {
    api<TypeDef[]>('/orders/consultations/types', { auth: false })
      .then((d) => setTypes(d))
      .catch(() => setLoadErr('بارگذاری فرم ممکن نشد. لطفاً صفحه را دوباره بارگذاری کنید.'));
  }, []);

  const def = useMemo(() => types?.find((t) => t.key === typeKey) || null, [types, typeKey]);
  useEffect(() => { if (types && typeKey && !def) setTypeKey(''); }, [types, typeKey, def]);

  const totalSteps = def ? def.steps.length + 1 : 0;
  const isContact = def ? step === def.steps.length : false;

  const mounted = useRef(false);
  useEffect(() => {
    // Move focus to the step heading on step changes (not on first load) for keyboard / screen-reader users.
    if (!mounted.current) { mounted.current = true; return; }
    headingRef.current?.focus();
  }, [step, typeKey, done]);

  function setVal(key: string, v: unknown) {
    setDetails((d) => ({ ...d, [key]: v }));
    setErrors((e) => { const n = { ...e }; delete n[key]; return n; });
  }

  function validateFields(fields: Field[]) {
    const errs: Record<string, string> = {};
    for (const f of fields) {
      const v = details[f.key];
      const empty = v === undefined || v === '' || (Array.isArray(v) && v.length === 0);
      if (empty) { if (f.required) errs[f.key] = `«${f.label_fa}» را وارد کنید`; continue; }
      if (f.kind === 'number') {
        const n = Number(toAsciiDigits(String(v)).replace(/,/g, ''));
        if (!Number.isFinite(n)) errs[f.key] = `«${f.label_fa}» باید عدد باشد`;
        else if ((f.min != null && n < f.min) || (f.max != null && n > f.max)) {
          errs[f.key] = `بین ${toFaDigits(f.min ?? 0)} تا ${toFaDigits(f.max ?? 0)} وارد کنید`;
        }
      }
      if (f.kind === 'text' && f.max_len && String(v).length > f.max_len) errs[f.key] = 'متن طولانی است';
    }
    return errs;
  }

  function validateContact() {
    const errs: Record<string, string> = {};
    const phone = toAsciiDigits(contact.phone).replace(/[\s\-()]/g, '');
    if (!phone) errs.phone = 'شماره موبایل را وارد کنید';
    else if (!PHONE_RE.test(phone)) errs.phone = 'شمارهٔ موبایل معتبر نیست (مثلاً ۰۹۱۲۱۲۳۴۵۶۷)';
    if (contact.email && !EMAIL_RE.test(contact.email.trim())) errs.email = 'ایمیل معتبر نیست';
    if (contact.contact_name.length > 128) errs.contact_name = 'نام طولانی است';
    return errs;
  }

  function next() {
    if (!def) return;
    const errs = validateFields(def.steps[step].fields);
    setErrors(errs);
    if (Object.keys(errs).length) {
      document.getElementById(`f-${Object.keys(errs)[0]}`)?.focus();
      return;
    }
    setStep((s) => s + 1);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!def) return;
    if (!isContact) { next(); return; }
    const errs = validateContact();
    setErrors(errs);
    if (Object.keys(errs).length) { document.getElementById(`f-${Object.keys(errs)[0]}`)?.focus(); return; }
    setSending(true); setServerErr('');
    try {
      const token = await ensureAccessToken();
      if (!token) {
        writeConsultDraft({ typeKey: def.key, step, details, contact, from, savedAt: Date.now() });
        setServerErr(SESSION_EXPIRED_FA);
        router.replace(loginPath(consultReturnPath(sp, { type: def.key, from }), 'consult'));
        return;
      }
      const g = getGuestToken();
      const body = {
        contact_name: contact.contact_name,
        email: (contact.email || '').trim(),
        note_fa: contact.note_fa,
        preferred_visit_jalali: contact.preferred_visit_jalali || null,
        phone: toAsciiDigits(contact.phone).replace(/[\s\-()]/g, ''),
        project_type: def.key,
        section_slug: from,
        details,
        honeypot: hp,
      };
      const j = await api<{ id: number }>('/orders/consultations', {
        method: 'POST',
        headers: g ? { 'X-Guest-Token': g } : {},
        body: JSON.stringify(body),
      });
      clearConsultDraft();
      setDone({ id: j.id });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.fields) {
          setErrors(err.fields);
          const firstStep = def.steps.findIndex((st) => st.fields.some((f) => err.fields && err.fields[f.key]));
          if (firstStep >= 0) setStep(firstStep);
        }
        setServerErr(err.message || 'ثبت درخواست ممکن نشد. دوباره تلاش کنید.');
        if (err.status === 401) {
          writeConsultDraft({ typeKey: def.key, step, details, contact, from, savedAt: Date.now() });
          router.replace(loginPath(consultReturnPath(sp, { type: def.key, from }), 'consult'));
        }
        return;
      }
      setServerErr('ارتباط با سرور برقرار نشد. اتصال اینترنت را بررسی کنید و دوباره تلاش کنید.');
    } finally {
      setSending(false);
    }
  }

  if (loadErr) return <div className="card" role="alert">{loadErr}</div>;
  if (!types) return <div className="card skeleton" style={{ height: 420 }} aria-busy="true" />;

  if (done) {
    return (
      <section className="card consult-done stack" aria-live="polite">
        <span className="consult-done-icon" aria-hidden="true"><SectionIcon name="shield" size={36} /></span>
        <h1 ref={headingRef} tabIndex={-1} style={{ margin: 0 }}>درخواست شما ثبت شد</h1>
        <p className="muted" style={{ margin: 0 }}>
          شمارهٔ پیگیری: <strong dir="ltr">{toFaDigits(done.id)}</strong> — همکاران {BRAND.name} دربارهٔ «{def?.label_fa}» با شما تماس می‌گیرند.
        </p>
        <div className="row" style={{ justifyContent: 'center' }}>
          <Link className="btn" href="/">بازگشت به صفحهٔ اصلی</Link>
          <Link className="btn secondary" href={FEATURES.projects ? '/solutions' : '/shop'}>{FEATURES.projects ? 'مشاهدهٔ راهکارها' : 'مشاهدهٔ فروشگاه'}</Link>
        </div>
      </section>
    );
  }

  if (!def) {
    return (
      <section className="stack" aria-labelledby="ctype-h">
        <div className="stack" style={{ gap: '0.35rem' }}>
          <h1 id="ctype-h" ref={headingRef} tabIndex={-1} style={{ margin: 0 }}>چه درخواستی دارید؟</h1>
          <p className="muted" style={{ margin: 0 }}>نوع درخواست را انتخاب کنید؛ فقط چند سؤال کوتاه مخصوص همان درخواست پرسیده می‌شود.</p>
        </div>
        <ul className="ctype-grid">
          {types.map((t) => (
            <li key={t.key}>
              <button type="button" className="ctype-card" onClick={() => { setTypeKey(t.key); setStep(0); setDetails({}); setErrors({}); }}>
                <span className="sub-icon"><SectionIcon name={TYPE_ICON[t.key]} /></span>
                <span className="sub-text">
                  <strong>{t.label_fa}</strong>
                  <span className="muted">{t.intro_fa}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  const stepTitles = [...def.steps.map((s) => s.title_fa), 'اطلاعات تماس'];
  const fields = isContact ? [] : def.steps[step].fields;

  return (
    <form className="consult-form card" onSubmit={submit} noValidate aria-labelledby="cf-h">
      <div className="consult-form-head">
        <span className="sub-icon" aria-hidden="true"><SectionIcon name={TYPE_ICON[def.key]} /></span>
        <div className="stack" style={{ gap: '0.15rem', flex: 1 }}>
          <h1 id="cf-h" ref={headingRef} tabIndex={-1} style={{ margin: 0, fontSize: 'var(--text-xl)' }}>{def.label_fa}</h1>
          <p className="muted" style={{ margin: 0 }}>{def.intro_fa}</p>
        </div>
        <button type="button" className="btn sm secondary" onClick={() => { setTypeKey(''); setStep(0); }}>تغییر نوع درخواست</button>
      </div>

      {FEATURES.smartPlanner && def.auto_package && step === 0 && (
        <p className="consult-hint">
          برای خانه می‌توانید ابتدا با <Link href={BUILDER_HREF}>«خانهٔ هوشمند من»</Link> پکیج پیشنهادی و قیمت تقریبی بگیرید.
        </p>
      )}

      <ol className="consult-steps" aria-label="مراحل فرم">
        {stepTitles.map((t, i) => (
          <li key={t} className={i === step ? 'is-active' : i < step ? 'is-done' : ''} aria-current={i === step ? 'step' : undefined}>
            <span className="cs-num" aria-hidden="true">{toFaDigits(i + 1)}</span>
            <span className="cs-label">{t}</span>
          </li>
        ))}
      </ol>
      <p className="sr-only" aria-live="polite">مرحلهٔ {toFaDigits(step + 1)} از {toFaDigits(totalSteps)}: {stepTitles[step]}</p>

      {serverErr && <div className="form-alert" role="alert">{serverErr}</div>}

      <div className="consult-fields">
        {fields.map((f) => <FieldInput key={f.key} f={f} value={details[f.key]} error={errors[f.key]} onChange={(v) => setVal(f.key, v)} />)}
        {isContact && (
          <>
            <TextField id="contact_name" label="نام و نام خانوادگی" value={contact.contact_name} autoComplete="name"
              error={errors.contact_name} onChange={(v) => setContact({ ...contact, contact_name: v })} />
            <TextField id="phone" label="شمارهٔ موبایل" required value={contact.phone} autoComplete="tel" inputMode="tel" dir="ltr"
              placeholder="09121234567" error={errors.phone} onChange={(v) => { setContact({ ...contact, phone: v }); setErrors((e) => ({ ...e, phone: '' })); }} />
            <TextField id="email" label="ایمیل (اختیاری)" value={contact.email} autoComplete="email" inputMode="email" dir="ltr"
              error={errors.email} onChange={(v) => setContact({ ...contact, email: v })} />
            <TextField id="preferred_visit_jalali" label="زمان مناسب تماس یا بازدید (اختیاری)" value={contact.preferred_visit_jalali}
              placeholder="مثلاً شنبه‌ها صبح" onChange={(v) => setContact({ ...contact, preferred_visit_jalali: v.slice(0, 32) })} />
            <div className="field field-wide">
              <label className="label" htmlFor="f-note_fa">توضیحات (اختیاری)</label>
              <textarea id="f-note_fa" className="input" rows={3} maxLength={2000} value={contact.note_fa}
                onChange={(e) => setContact({ ...contact, note_fa: e.target.value })} />
            </div>
          </>
        )}
      </div>
      {isContact && (
        <div className="sr-only" aria-hidden="true">
          <label htmlFor="f-website">وب‌سایت</label>
          <input id="f-website" tabIndex={-1} autoComplete="off" value={hp} onChange={(e) => setHp(e.target.value)} />
        </div>
      )}

      <div className="consult-actions">
        {step > 0 && <button type="button" className="btn secondary" onClick={() => { setErrors({}); setStep((s) => s - 1); }}>مرحلهٔ قبل</button>}
        <button type="submit" className="btn" disabled={sending}>
          {isContact ? (sending ? 'در حال ارسال…' : 'ثبت درخواست') : 'مرحلهٔ بعد'}
        </button>
      </div>
    </form>
  );
}

function TextField({
  id, label, value, onChange, error, required, placeholder, autoComplete, inputMode, dir,
}: {
  id: string; label: string; value: string; onChange: (v: string) => void; error?: string; required?: boolean;
  placeholder?: string; autoComplete?: string; inputMode?: 'tel' | 'email' | 'numeric' | 'text'; dir?: 'ltr' | 'rtl';
}) {
  return (
    <div className="field">
      <label className="label" htmlFor={`f-${id}`}>{label}{required && <span className="req" aria-hidden="true"> *</span>}</label>
      <input id={`f-${id}`} className={`input${error ? ' invalid' : ''}`} value={value} onChange={(e) => onChange(e.target.value)}
        required={required} aria-required={required || undefined} aria-invalid={!!error || undefined}
        aria-describedby={error ? `e-${id}` : undefined} placeholder={placeholder} autoComplete={autoComplete}
        inputMode={inputMode} dir={dir} />
      {error && <p id={`e-${id}`} className="field-error" role="alert">{error}</p>}
    </div>
  );
}

function FieldInput({ f, value, error, onChange }: { f: Field; value: unknown; error?: string; onChange: (v: unknown) => void }) {
  const errId = error ? `e-${f.key}` : undefined;
  if (f.kind === 'select' || f.kind === 'multi') {
    const multi = f.kind === 'multi';
    const arr = multi ? ((value as string[]) || []) : [];
    return (
      <fieldset className="field field-wide choice-set" aria-invalid={!!error || undefined} aria-describedby={errId}>
        <legend className="label">{f.label_fa}{f.required && <span className="req" aria-hidden="true"> *</span>}{multi && <span className="muted"> (چند گزینه)</span>}</legend>
        <div className="choices">
          {(f.options || []).map((o, i) => {
            const checked = multi ? arr.includes(o.value) : value === o.value;
            return (
              <label key={o.value} className={`choice${checked ? ' is-checked' : ''}`}>
                <input
                  id={i === 0 ? `f-${f.key}` : undefined}
                  type={multi ? 'checkbox' : 'radio'}
                  name={f.key}
                  value={o.value}
                  checked={checked}
                  onChange={() => {
                    if (multi) onChange(checked ? arr.filter((x) => x !== o.value) : [...arr, o.value]);
                    else onChange(o.value);
                  }}
                />
                <span>{o.label_fa}</span>
              </label>
            );
          })}
        </div>
        {error && <p id={errId} className="field-error" role="alert">{error}</p>}
      </fieldset>
    );
  }
  return (
    <TextField
      id={f.key}
      label={f.label_fa}
      required={f.required}
      value={value == null ? '' : String(value)}
      onChange={(v) => onChange(v)}
      error={error}
      placeholder={f.placeholder_fa}
      inputMode={f.kind === 'number' ? 'numeric' : 'text'}
    />
  );
}
