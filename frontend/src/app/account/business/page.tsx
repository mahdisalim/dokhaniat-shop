'use client';

import { Suspense, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, Me } from '@/lib/api';
import { FEATURES } from '@/lib/features';
import { safeNext } from '@/lib/loginRequired';
import { useToast } from '@/context/ToastContext';
import WholesaleRequest, { BusinessDocument, DocumentKind } from '@/components/account/WholesaleRequest';

import JalaliDate from '@/components/account/JalaliDate';
import { toAsciiDigits } from '@/lib/display';

function validNationalId(raw: string, company: boolean) {
  if (!raw) return true;
  const value = toAsciiDigits(raw);
  if (!(company ? /^\d{11}$/ : /^\d{10}$/).test(value) || /^(.)\1+$/.test(value)) return false;
  const digits = Array.from(value, Number);
  if (company) {
    const weights = [29, 27, 23, 19, 17];
    const sum = digits.slice(0, 10).reduce((n, d, i) => n + (d + digits[9] + 2) * weights[i % 5], 0);
    return sum % 11 % 10 === digits[10];
  }
  const sum = digits.slice(0, 9).reduce((n, d, i) => n + d * (10 - i), 0) % 11;
  return (sum < 2 ? sum : 11 - sum) === digits[9];
}

const blank = { business_name: '', business_type: '', city: '', address: '', entity_type: 'person',
  company_name: '', national_id: '', registration_no: '', economic_code: '', province: '',
  postal_code: '', landline: '', license_type: '', license_no: '', license_issuer: '', license_expires_at: '' };
type Fields = typeof blank;
type Profile = Partial<Fields> & { consent_at: string; documents: BusinessDocument[]; national_id_last4?: string };
type Config = { business_types: DocumentKind[]; doc_types: DocumentKind[] };
const optionalFields: [keyof Fields, string][] = [
  ['company_name', 'نام شرکت'], ['registration_no', 'شماره ثبت'], ['economic_code', 'کد اقتصادی'],
  ['province', 'استان'], ['postal_code', 'کد پستی'], ['landline', 'تلفن ثابت'],
  ['license_type', 'نوع مجوز'], ['license_no', 'شماره مجوز'], ['license_issuer', 'مرجع صدور'],
];

function BusinessForm() {
  const toast = useToast();
  const router = useRouter();
  const search = useSearchParams();
  const vendorId = Number(search.get('vendor'));
  const returnPath = safeNext(search.get('next'), '/account/wholesale');
  const [fields, setFields] = useState<Fields>(blank);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [config, setConfig] = useState<Config | null>(null);
  const [user, setUser] = useState<Me | null>(null);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [showRequest, setShowRequest] = useState(false);

  const lastSaved = useRef('');
  const queue = useRef(Promise.resolve());
  const idValid = validNationalId(fields.national_id.trim(), fields.entity_type === 'company');

  function load() {
    setError('');
    Promise.all([api<Profile | null>('/orders/b2b/me'), api<Config>('/orders/b2b/config', { auth: false }), api<Me>('/auth/me')])
      .then(([saved, config, account]) => {
        setProfile(saved); setConfig(config); setUser(account);
        if (!saved) return;
        const initial = Object.fromEntries(Object.entries(blank).map(([field, value]) => [
          field, saved[field as keyof Fields] ?? value,
        ])) as Fields;
        lastSaved.current = JSON.stringify(initial);
        setFields(initial);
        setConsent(Boolean(saved.consent_at));
      }).catch((err: Error) => setError(err.message));
  }

  useEffect(() => {
    if (FEATURES.wholesale) load();
  }, []);

  function field(name: keyof Fields, label: string, required = false, type = 'text') {
    return <label key={name} className="stack">{label}
      <input className="input" type={type} value={fields[name]} required={required}
        onChange={(event) => setFields({ ...fields, [name]: event.target.value })} />
    </label>;
  }

  function persist(submitted: Fields) {
    const fingerprint = JSON.stringify(submitted);
    const write = queue.current.then(async () => {
      if (fingerprint === lastSaved.current) return;
      const { national_id, license_expires_at, ...values } = submitted;
      const saved = await api<Profile>('/orders/b2b/me', {
        method: 'PUT', body: JSON.stringify({ ...values, consent: true,
          license_expires_at: license_expires_at || null, ...(national_id.trim() ? { national_id } : {}),
        }),
      });
      setProfile(saved);
      lastSaved.current = fingerprint;
      toast.push('ذخیره شد', 'ok');
    });
    queue.current = write.catch(() => {});
    return write;
  }

  useEffect(() => {
    if (!user?.phone_verified || !consent || !idValid || !fields.business_name.trim() ||
        !fields.city.trim() || !fields.address.trim() || !fields.business_type) return;
    const timer = setTimeout(() => {
      persist(fields).then(() => setError('')).catch((err: Error) => setError(err.message));
    }, 800);
    return () => clearTimeout(timer);
  }, [fields, user, consent, idValid]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!idValid) return;
    setBusy(true);
    try {
      await persist(fields);
      setError('');
      if (Number.isSafeInteger(vendorId) && vendorId > 0) setShowRequest(true);
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  if (!FEATURES.wholesale) return <p>فروش عمده فعال نیست</p>;
  return <section className="card stack">
    <h1>پروفایل کسب‌وکار</h1>
    <p>این اطلاعات یک‌بار ذخیره می‌شود و برای درخواست از هر فروشنده استفاده می‌شود.</p>
    {error && <p role="alert">{error}</p>}
    {!config && (error ? <button className="btn secondary" onClick={load}>تلاش دوباره</button>
      : <div className="skeleton" style={{ height: 220 }} />)}
    {config && <form className="stack" onSubmit={save}>
      <h2>کسب‌وکار شما</h2>
      {field('business_name', 'نام تجاری', true)}
      <label className="stack">نوع کسب‌وکار
        <select className="input" required value={fields.business_type}
          onChange={(event) => setFields({ ...fields, business_type: event.target.value })}>
          <option value="">انتخاب کنید</option>
          {config.business_types.map((kind) => <option value={kind.code} key={kind.code}>{kind.label_fa}</option>)}
        </select>
      </label>
      {field('city', 'شهر', true)}
      {field('address', 'نشانی', true)}
      {user?.phone_verified ? <p>موبایل حساب <bdi>{user.phone}</bdi></p>
        : <Link className="btn secondary" href="/account/profile">تأیید شمارهٔ موبایل در تنظیمات حساب</Link>}
      <details>
        <summary>هویت و مجوز (اگر فروشنده بخواهد)</summary>
        <div className="stack">
          <label className="stack">نوع شخصیت
            <select className="input" value={fields.entity_type} onChange={(event) => setFields({ ...fields, entity_type: event.target.value })}>
              <option value="person">حقیقی</option><option value="company">حقوقی</option>
            </select>
          </label>
          {optionalFields.map(([name, label]) => field(name, label))}
          {field('national_id', fields.entity_type === 'company' ? 'شناسهٔ ملی' : 'کد ملی')}
          {profile?.national_id_last4 && <p>چهار رقم آخر {profile.national_id_last4}</p>}
          {!idValid && <p role="status">کد ملی یا شناسهٔ ملی معتبر نیست</p>}
          <JalaliDate id="license-expiry" label="تاریخ انقضای مجوز" value={fields.license_expires_at}
            onChange={(value) => setFields((current) => current.license_expires_at === value ? current : { ...current, license_expires_at: value })} />
        </div>
      </details>
      <label className="row"><input type="checkbox" required checked={consent} onChange={(event) => setConsent(event.target.checked)} />
        قوانین خرید عمده ⚖
      </label>
      <button className="btn" disabled={busy || !user?.phone_verified || !idValid}>
        {vendorId > 0 ? 'ذخیره و ادامهٔ درخواست' : 'ذخیره'}
      </button>
    </form>}
    {showRequest && config && profile && <WholesaleRequest vendorId={vendorId} documents={profile.documents}
      kinds={config.doc_types} close={() => setShowRequest(false)} onSent={() => router.push(returnPath)} />}
  </section>;
}

export default function BusinessProfilePage() {
  return <Suspense fallback={<div className="skeleton" style={{ height: 220 }} />}><BusinessForm /></Suspense>;
}
