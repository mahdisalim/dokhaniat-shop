'use client';
import { useRef, useState } from 'react';
import { apiUrl, MODE_FA, SALES_FA, vapi, vupload } from '@/lib/api';
import { isoToJalaliText } from '@/lib/jalali';
import Msg from '@/components/Msg';
import { asciiDigits } from '@/components/useSignupConfig';
import { IR_CITIES, IR_PROVINCES, iranCitiesForProvince } from '@/lib/iran-locations';
import CityChips from './CityChips';
import LocationSelect from './LocationSelect';
import DocTile from './DocTile';
import JalaliDate from './JalaliDate';
import type { License, LicenseType, Onboarding, SectionKey } from './types';

export type StepProps = { st: Onboarding; onState: (s: Onboarding) => void; onNext: () => void };

function useSave(onState: (s: Onboarding) => void) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');
  async function run(fn: () => Promise<Onboarding>, okText = 'ذخیره شد') {
    setBusy(true); setErr(''); setOk('');
    try { const s = await fn(); onState(s); setOk(okText); return true; }
    catch (e) { setErr((e as Error).message); return false; }
    finally { setBusy(false); }
  }
  return { busy, err, ok, run, setErr };
}

const put = (section: SectionKey, body: unknown) => vapi<Onboarding>(`/me/onboarding/${section}`, { method: 'PUT', body: JSON.stringify(body) });

/** Section header: what is missing, what the reviewer said, whether it is locked. */
export function SectionNote({ st, section }: { st: Onboarding; section: SectionKey }) {
  const s = st.sections[section];
  return (
    <>
      {s.review === 'rejected' && <div className="vp-msg err" role="alert"><b>نیاز به اصلاح:</b> {s.reason || 'لطفاً این بخش را بازبینی کنید.'}</div>}
      {s.review === 'approved' && <Msg kind="ok" text="این بخش تأیید شده است." />}
      {!s.editable && s.review !== 'approved' && <Msg text={st.profile.status === 'submitted' ? 'درخواست در حال بررسی است؛ فعلاً قابل ویرایش نیست.' : 'این بخش در وضعیت فعلی قابل ویرایش نیست.'} />}
      {s.editable && s.missing.length > 0 && <small className="muted">باقی‌مانده: {s.missing.join('، ')}</small>}
    </>
  );
}

function Actions({ busy, locked, label = 'ذخیره و ادامه' }: { busy: boolean; locked: boolean; label?: string }) {
  if (locked) return null;
  return <div className="full vp-actions"><button className="btn" disabled={busy}>{busy ? 'در حال ذخیره…' : label}</button></div>;
}

// ------------------------------------------------------------------ 1. identity
export function IdentityStep({ st, onState, onNext }: StepProps) {
  const i = st.identity;
  const locked = !st.sections.identity.editable;
  const [v, setV] = useState({ entity_type: i.entity_type || 'person', first_name: i.first_name, last_name: i.last_name, national_id: '',
    company_name: i.company_name, company_national_id: i.company_national_id, company_reg_no: i.company_reg_no });
  const s = useSave(onState);
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement>) => setV({ ...v, [k]: e.target.value });
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const body = { ...v, national_id: v.national_id.trim() ? asciiDigits(v.national_id) : null, company_national_id: asciiDigits(v.company_national_id) };
    if (await s.run(() => put('identity', body))) onNext();
  }
  return (
    <form className="vp-form" onSubmit={save}>
      <div className="full"><SectionNote st={st} section="identity" /></div>
      <fieldset className="full vp-fieldset" disabled={locked}>
        <legend className="label">نوع شخص</legend>
        <div className="vp-tabs" role="radiogroup" aria-label="نوع شخص">
          {([['person', 'شخص حقیقی'], ['company', 'شخص حقوقی (شرکت)']] as const).map(([k, l]) => (
            <button key={k} type="button" role="radio" aria-checked={v.entity_type === k} className={v.entity_type === k ? 'on' : ''} onClick={() => setV({ ...v, entity_type: k })}>{l}</button>
          ))}
        </div>
      </fieldset>
      <fieldset className="full vp-form vp-fieldset" disabled={locked}>
        <div><label className="label" htmlFor="fn">نام{v.entity_type === 'company' ? ' مدیرعامل' : ''}</label><input id="fn" className="input" autoComplete="given-name" value={v.first_name} onChange={set('first_name')} required /></div>
        <div><label className="label" htmlFor="ln">نام خانوادگی</label><input id="ln" className="input" autoComplete="family-name" value={v.last_name} onChange={set('last_name')} required /></div>
        <div className="full"><label className="label" htmlFor="nid">کد ملی</label>
          <input id="nid" className="input" dir="ltr" inputMode="numeric" autoComplete="off" maxLength={10} value={v.national_id} onChange={set('national_id')}
            required={!i.national_id_set} placeholder={i.national_id_set ? i.national_id_masked : '۱۰ رقم'} aria-describedby="nid-h" />
          <small id="nid-h" className="muted">{i.national_id_set ? 'ثبت شده است؛ فقط برای تغییر دوباره وارد کنید. ' : ''}کد ملی رمزنگاری‌شده نگه‌داری می‌شود و فقط برای احراز هویت استفاده می‌شود.</small></div>
        {v.entity_type === 'company' && (
          <>
            <div className="full"><label className="label" htmlFor="cn">نام شرکت</label><input id="cn" className="input" autoComplete="organization" value={v.company_name} onChange={set('company_name')} required /></div>
            <div><label className="label" htmlFor="cid">شناسهٔ ملی شرکت</label><input id="cid" className="input" dir="ltr" inputMode="numeric" maxLength={11} value={v.company_national_id} onChange={set('company_national_id')} required placeholder="۱۱ رقم" /></div>
            <div><label className="label" htmlFor="crn">شمارهٔ ثبت</label><input id="crn" className="input" dir="ltr" inputMode="numeric" value={v.company_reg_no} onChange={set('company_reg_no')} required /></div>
          </>
        )}
      </fieldset>
      <div className="full"><Msg kind="err" text={s.err} /></div>
      <Actions busy={s.busy} locked={locked} />
    </form>
  );
}

// ------------------------------------------------------------------ 2. store
export function StoreStep({ st, onState, onNext }: StepProps) {
  const x = st.store;
  const locked = !st.sections.store.editable;
  const wh = x.warehouse || { title: 'انبار اصلی', province: '', city: '', address: '', postal_code: '', phone: '' };
  const [v, setV] = useState({ shop_name_fa: x.shop_name_fa, description_fa: x.description_fa, phone: x.phone, email: x.email, landline: x.landline, city: x.city, address: x.address, postal_code: x.postal_code || '' });
  const [w, setW] = useState(wh);
  const warehouseCityOptions = iranCitiesForProvince(w.province);
  const [same, setSame] = useState(!x.warehouse || (wh.city === x.city && wh.address === x.address && !!x.address));
  const s = useSave(onState);
  const logo = useSave(onState);
  const [preview, setPreview] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setV({ ...v, [k]: e.target.value });
  const setw = (k: keyof typeof w) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setW({ ...w, [k]: e.target.value });
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const warehouse = same ? { ...w, city: v.city, address: v.address } : w;
    const body = { ...v, phone: asciiDigits(v.phone), landline: asciiDigits(v.landline), postal_code: asciiDigits(v.postal_code), warehouse: { ...warehouse, postal_code: asciiDigits(warehouse.postal_code), phone: asciiDigits(warehouse.phone) } };
    if (await s.run(() => put('store', body))) onNext();
  }
  async function upLogo(f: File | undefined) {
    if (!f) return;
    if (f.size > st.limits.logo_max_mb * 1048576) { logo.setErr(`حداکثر حجم لوگو ${st.limits.logo_max_mb.toLocaleString('fa-IR')} مگابایت است`); return; }
    setPreview(URL.createObjectURL(f));
    const fd = new FormData(); fd.append('file', f);
    await logo.run(() => vupload<Onboarding>('/me/logo', fd), 'لوگو بارگذاری شد');
    if (fileRef.current) fileRef.current.value = '';
  }
  const logoSrc = preview || (x.logo_url ? apiUrl(x.logo_url) : '');
  return (
    <form className="vp-form" onSubmit={save}>
      <div className="full"><SectionNote st={st} section="store" /></div>
      <fieldset className="full vp-form vp-fieldset" disabled={locked}>
        <div className="full vp-logo-row">
          <div className="vp-logo" aria-hidden={!logoSrc}>{logoSrc ? <img src={logoSrc} alt="لوگوی فروشگاه" /> : <span>لوگو</span>}</div>
          <div className="stack" style={{ gap: 'var(--space-1)' }}>
            <label className="btn secondary sm vp-file">
              {x.logo_url ? 'تغییر لوگو' : 'بارگذاری لوگو'} <span className="muted">(اختیاری)</span>
              <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => upLogo(e.target.files?.[0])} />
            </label>
            <small className="muted">PNG، JPG یا WebP، حداکثر {st.limits.logo_max_mb.toLocaleString('fa-IR')} مگابایت؛ در صفحهٔ عمومی فروشگاه نمایش داده می‌شود.</small>
            <Msg kind="err" text={logo.err} /><Msg kind="ok" text={logo.ok} />
          </div>
        </div>
        <div><label className="label" htmlFor="sn">نام فروشگاه</label><input id="sn" className="input" value={v.shop_name_fa} onChange={set('shop_name_fa')} required minLength={2} /></div>
        <div><label className="label" htmlFor="slug">نشانی فروشگاه</label><input id="slug" className="input" dir="ltr" value={x.slug} disabled readOnly /></div>
        <div><label className="label" htmlFor="mob">موبایل (اعلان سفارش‌ها)</label><input id="mob" className="input" dir="ltr" type="tel" inputMode="tel" autoComplete="tel" placeholder="09xxxxxxxxx" value={v.phone} onChange={set('phone')} required /></div>
        <div><label className="label" htmlFor="ll">تلفن ثابت <span className="muted">(اختیاری)</span></label><input id="ll" className="input" dir="ltr" type="tel" inputMode="tel" placeholder="021xxxxxxxx" value={v.landline} onChange={set('landline')} /></div>
        <div><label className="label" htmlFor="em">ایمیل <span className="muted">(اختیاری)</span></label><input id="em" className="input" dir="ltr" type="email" autoComplete="email" value={v.email} onChange={set('email')} /></div>
        <LocationSelect id="city" label="شهر فروشگاه" options={IR_CITIES} value={v.city} onChange={(city) => setV({ ...v, city })} required />
        <div className="full"><label className="label" htmlFor="addr">نشانی فروشگاه</label><textarea id="addr" className="input" rows={2} value={v.address} onChange={set('address')} required minLength={3} /></div>
        <div><label className="label" htmlFor="sp">کد پستی فروشگاه</label><input id="sp" className="input" dir="ltr" inputMode="numeric" maxLength={10} value={v.postal_code} onChange={set('postal_code')} required={st.profile.status !== 'approved'} /></div>
        <div className="full"><label className="label" htmlFor="desc">دربارهٔ فروشگاه <span className="muted">(اختیاری)</span></label><textarea id="desc" className="input" rows={3} value={v.description_fa} onChange={set('description_fa')} /></div>
        <div className="full"><h3 className="vp-h3">انبار ارسال</h3>
          <label className="vp-check"><input type="checkbox" checked={same} onChange={(e) => setSame(e.target.checked)} /> همان نشانی فروشگاه</label></div>
        {!same && (
          <>
            <LocationSelect id="wpv" label="استان انبار" options={IR_PROVINCES} value={w.province} onChange={(province) => setW({ ...w, province })} />
            <LocationSelect id="wc" label="شهر انبار" options={warehouseCityOptions} value={w.city} onChange={(city) => setW({ ...w, city })} required />
            <div className="full"><label className="label" htmlFor="wa">نشانی انبار</label><textarea id="wa" className="input" rows={2} value={w.address} onChange={setw('address')} required minLength={3} /></div>
          </>
        )}
        <div><label className="label" htmlFor="wp">کد پستی انبار</label><input id="wp" className="input" dir="ltr" inputMode="numeric" maxLength={10} value={w.postal_code} onChange={setw('postal_code')} required={st.profile.status !== 'approved'} /></div>
        <div><label className="label" htmlFor="wt">تلفن انبار <span className="muted">(اختیاری)</span></label><input id="wt" className="input" dir="ltr" type="tel" inputMode="tel" value={w.phone} onChange={setw('phone')} /></div>
      </fieldset>
      <div className="full"><Msg kind="err" text={s.err} /></div>
      <Actions busy={s.busy} locked={locked} />
    </form>
  );
}

// ------------------------------------------------------------------ 3. licences + documents
function LicenseForm({ types, initial, onSave, onCancel, busy }: {
  types: LicenseType[]; initial?: Partial<License> & { type: string }; busy: boolean;
  onSave: (b: { type: string; number: string; issuer: string; expires_at: string }) => void; onCancel: () => void;
}) {
  const [v, setV] = useState({ type: initial?.type || types[0]?.key || '', number: initial?.number || '', issuer: initial?.issuer || '', expires_at: initial?.expires_at || '' });
  const id = `lf-${initial?.id || 'new'}`;
  return (
    <div className="vp-form vp-subform" role="group" aria-label="مشخصات مجوز">
      <div><label className="label" htmlFor={`${id}-t`}>نوع مجوز</label>
        <select id={`${id}-t`} className="select" value={v.type} onChange={(e) => setV({ ...v, type: e.target.value })}>
          {types.map((t) => <option key={t.key} value={t.key}>{t.label_fa}{t.required ? ' (الزامی)' : ''}</option>)}
        </select></div>
      <div><label className="label" htmlFor={`${id}-n`}>شمارهٔ مجوز</label><input id={`${id}-n`} className="input" dir="ltr" value={v.number} onChange={(e) => setV({ ...v, number: e.target.value })} required /></div>
      <div><label className="label" htmlFor={`${id}-i`}>مرجع صادرکننده <span className="muted">(اختیاری)</span></label><input id={`${id}-i`} className="input" value={v.issuer} onChange={(e) => setV({ ...v, issuer: e.target.value })} /></div>
      <div className="full"><JalaliDate id={`${id}-e`} label="تاریخ انقضا" value={v.expires_at} onChange={(iso) => setV((o) => ({ ...o, expires_at: iso }))} required /></div>
      <div className="full row">
        <button type="button" className="btn" disabled={busy || !v.number.trim() || !v.expires_at} onClick={() => onSave(v)}>{busy ? 'در حال ذخیره…' : 'ذخیرهٔ مجوز'}</button>
        <button type="button" className="btn secondary" onClick={onCancel}>انصراف</button>
      </div>
    </div>
  );
}

function ExpiryChip({ lic }: { lic: License }) {
  if (lic.days_left === null) return null;
  const cls = lic.days_left < 0 ? 'expired' : lic.days_left <= 30 ? 'soon' : 'ok';
  const txt = lic.days_left < 0 ? 'منقضی شده' : lic.days_left === 0 ? 'امروز منقضی می‌شود' : `${lic.days_left.toLocaleString('fa-IR')} روز مانده`;
  return <span className={`vp-exp ${cls}`}>انقضا: {isoToJalaliText(lic.expires_at)} · {txt}</span>;
}

export function LicensesStep({ st, onState, onNext }: StepProps) {
  const locked = !st.sections.licenses.editable;
  const s = useSave(onState);
  const [adding, setAdding] = useState<string | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [uploading, setUploading] = useState<{ lid: number; name: string; preview: string } | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<{ kind: 'document' | 'license'; id: number } | null>(null);
  const maxMb = st.limits.doc_max_mb;
  async function saveLicense(b: { type: string; number: string; issuer: string; expires_at: string }, id?: number) {
    const body = JSON.stringify({ ...b, number: asciiDigits(b.number) });
    const ok = await s.run(() => (id ? vapi<Onboarding>(`/me/licenses/${id}`, { method: 'PUT', body }) : vapi<Onboarding>('/me/licenses', { method: 'POST', body })), 'مجوز ذخیره شد؛ حالا فایل آن را بارگذاری کنید.');
    if (ok) { setAdding(null); setEditing(null); }
  }
  async function upload(lic: License, f: File | undefined, input: HTMLInputElement) {
    if (!f) return;
    if (f.size > maxMb * 1048576) { s.setErr(`حداکثر حجم فایل ${maxMb.toLocaleString('fa-IR')} مگابایت است`); input.value = ''; return; }
    setUploading({ lid: lic.id, name: f.name, preview: f.type.startsWith('image/') ? URL.createObjectURL(f) : '' });
    const fd = new FormData();
    fd.append('file', f); fd.append('kind', 'license'); fd.append('title', lic.type_fa); fd.append('license_id', String(lic.id));
    await s.run(() => vupload<Onboarding>('/me/documents', fd), 'فایل بارگذاری شد');
    setUploading(null); input.value = '';
  }
  const byType = (k: string) => st.licenses.filter((l) => l.type === k);
  return (
    <div className="stack">
      <SectionNote st={st} section="licenses" />
      <p className="muted" style={{ margin: 0 }}>برای هر مجوز الزامی، مشخصات و تصویر یا PDF آن را بارگذاری کنید (PDF، JPG، PNG یا WebP، حداکثر {maxMb.toLocaleString('fa-IR')} مگابایت). فایل‌ها خصوصی‌اند و فقط مدیر فروشگاه آن‌ها را می‌بیند. با منقضی شدن مجوز الزامی، فروش به‌طور خودکار متوقف می‌شود.</p>
      {st.license_types.map((t) => (
        <section key={t.key} className="vp-lic-group" aria-labelledby={`lt-${t.key}`}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h3 id={`lt-${t.key}`} className="vp-h3">{t.label_fa} {t.required ? <span className="vp-req">الزامی</span> : <span className="muted">(اختیاری)</span>}</h3>
            {!locked && adding !== t.key && <button type="button" className="btn secondary sm" onClick={() => { setAdding(t.key); setEditing(null); }}>{byType(t.key).length ? 'افزودن / تمدید' : 'افزودن مجوز'}</button>}
          </div>
          {adding === t.key && <LicenseForm types={st.license_types} initial={{ type: t.key }} busy={s.busy} onSave={(b) => saveLicense(b)} onCancel={() => setAdding(null)} />}
          {byType(t.key).map((lic) => (
            <article key={lic.id} className={`vp-lic ${lic.status}`}>
              {editing === lic.id ? (
                <LicenseForm types={st.license_types} initial={lic} busy={s.busy} onSave={(b) => saveLicense(b, lic.id)} onCancel={() => setEditing(null)} />
              ) : (
                <>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <div className="stack" style={{ gap: 2 }}>
                      <b dir="auto">شماره {lic.number}</b>
                      {lic.issuer && <small className="muted">{lic.issuer}</small>}
                      <ExpiryChip lic={lic} />
                    </div>
                    <span className={`vp-pill ${lic.status}`}>{lic.status_fa}</span>
                  </div>
                  {lic.status === 'rejected' && lic.reject_reason && <div className="vp-msg err" role="alert">دلیل رد: {lic.reject_reason}</div>}
                  <div className="vp-docs">
                    {lic.documents.map((d) => (
                      <DocTile key={d.id} doc={d} canDelete={!locked && lic.status !== 'approved'}
                        onDelete={() => setDeleteTarget({ kind: 'document', id: d.id })} />
                    ))}
                    {uploading?.lid === lic.id && (
                      <div className="vp-doc uploading" role="status"><span className="vp-doc-thumb">{uploading.preview ? <img src={uploading.preview} alt="" /> : 'PDF'}</span>
                        <div className="vp-doc-meta"><b>{uploading.name}</b><small className="muted">در حال بارگذاری…</small></div></div>
                    )}
                    {!lic.documents.length && !uploading && <small className="vp-reason">هنوز فایلی بارگذاری نشده است.</small>}
                  </div>
                  {!locked && lic.status !== 'approved' && (
                    <div className="row">
                      <label className="btn sm vp-file">بارگذاری فایل مجوز
                        <input type="file" accept="application/pdf,image/jpeg,image/png,image/webp" onChange={(e) => upload(lic, e.target.files?.[0], e.currentTarget)} disabled={s.busy} />
                      </label>
                      <button type="button" className="btn ghost sm" onClick={() => { setEditing(lic.id); setAdding(null); }}>ویرایش</button>
                      <button type="button" className="btn ghost sm" onClick={() => setDeleteTarget({ kind: 'license', id: lic.id })}>حذف</button>
                    </div>
                  )}
                </>
              )}
            </article>
          ))}
          {!byType(t.key).length && adding !== t.key && <small className={t.required ? 'vp-reason' : 'muted'}>{t.required ? 'هنوز ثبت نشده — برای فروش الزامی است.' : 'ثبت نشده'}</small>}
        </section>
      ))}
      <Msg kind="err" text={s.err} /><Msg kind="ok" text={s.ok} />
      {deleteTarget && <div className="vp-confirm-backdrop"><section className="vp-confirm-card stack" role="dialog" aria-modal="true" aria-labelledby="delete-license-title">
        <h2 id="delete-license-title">تأیید حذف</h2>
        <p>{deleteTarget.kind === 'document' ? 'این فایل حذف شود؟' : 'این مجوز و فایل‌هایش حذف شود؟'}</p>
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn secondary" onClick={() => setDeleteTarget(null)}>انصراف</button>
          <button type="button" className="btn danger" disabled={s.busy} onClick={() => {
            const path = deleteTarget.kind === 'document' ? `/me/documents/${deleteTarget.id}` : `/me/licenses/${deleteTarget.id}`;
            const success = deleteTarget.kind === 'document' ? 'فایل حذف شد' : 'مجوز حذف شد';
            setDeleteTarget(null);
            void s.run(() => vapi<Onboarding>(path, { method: 'DELETE' }), success);
          }}>حذف</button>
        </div>
      </section></div>}
      <div className="vp-actions"><button type="button" className="btn" onClick={onNext}>ادامه</button></div>
    </div>
  );
}

// ------------------------------------------------------------------ 4. finance
export function FinanceStep({ st, onState, onNext }: StepProps) {
  const f = st.finance;
  const locked = !st.sections.finance.editable;
  const [v, setV] = useState({ iban: '', holder_name: f.holder_name, bank_name: f.bank_name });
  const s = useSave(onState);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const digits = asciiDigits(v.iban).replace(/[^0-9]/g, '');
    if (digits && digits.length !== 24) { s.setErr('شماره شبا باید ۲۴ رقم بعد از IR باشد'); return; }
    if (await s.run(() => put('finance', { iban: digits ? `IR${digits}` : null, holder_name: v.holder_name, bank_name: v.bank_name }))) onNext();
  }
  return (
    <form className="vp-form" onSubmit={save}>
      <div className="full"><SectionNote st={st} section="finance" /></div>
      <fieldset className="full vp-form vp-fieldset" disabled={locked}>
        <div className="full"><label className="label" htmlFor="iban">شماره شبا</label>
          <div className="vp-iban" dir="ltr"><span aria-hidden="true">IR</span>
            <input id="iban" className="input" inputMode="numeric" autoComplete="off" maxLength={30} value={v.iban} onChange={(e) => setV({ ...v, iban: e.target.value })}
              required={!f.iban_set} placeholder={f.iban_set ? f.iban_masked.replace(/^IR/, '') : '۲۴ رقم'} aria-describedby="iban-h" /></div>
          <small id="iban-h" className="muted">{f.iban_set ? `ثبت شده (${f.iban_masked})؛ فقط برای تغییر دوباره وارد کنید. ` : ''}شبا رمزنگاری‌شده ذخیره می‌شود و برای تسویهٔ فروش استفاده خواهد شد.</small></div>
        <div><label className="label" htmlFor="hn">نام صاحب حساب</label><input id="hn" className="input" value={v.holder_name} onChange={(e) => setV({ ...v, holder_name: e.target.value })} required minLength={2} /></div>
        <div><label className="label" htmlFor="bn">نام بانک <span className="muted">(اختیاری)</span></label><input id="bn" className="input" value={v.bank_name} onChange={(e) => setV({ ...v, bank_name: e.target.value })} /></div>
      </fieldset>
      <div className="full"><Msg kind="err" text={s.err} /></div>
      <Actions busy={s.busy} locked={locked} />
    </form>
  );
}

// ------------------------------------------------------------------ 5. operating model
export function OperationsStep({ st, onState, onNext }: StepProps) {
  const o = st.operations;
  const locked = !st.sections.operations.editable;
  const [v, setV] = useState({ ...o, delivery_modes: o.delivery_modes.filter((m) => o.pickup_enabled || m !== 'in_person_pickup') });
  const s = useSave(onState);
  const toggle = (m: string) => setV({ ...v, delivery_modes: v.delivery_modes.includes(m) ? v.delivery_modes.filter((x) => x !== m) : [...v.delivery_modes, m] });
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (await s.run(() => put('operations', v))) onNext();
  }
  return (
    <form className="vp-form" onSubmit={save}>
      <div className="full"><SectionNote st={st} section="operations" /></div>
      {!(st.profile.status === 'approved' && st.profile.wholesale_enabled) && <fieldset className="full vp-fieldset" disabled={locked}>
        <legend className="label">نوع فروش</legend>
        <div className="vp-tabs" role="radiogroup" aria-label="نوع فروش">
          {Object.entries(SALES_FA).filter(([k]) => st.profile.wholesale_enabled || k === "retail_only").map(([k, l]) => (
            <button key={k} type="button" role="radio" aria-checked={v.sales_mode === k} className={v.sales_mode === k ? 'on' : ''} onClick={() => setV({ ...v, sales_mode: k })}>{l}</button>
          ))}
        </div>
      </fieldset>}
      <fieldset className="full vp-fieldset" disabled={locked}>
        <legend className="label">روش‌های تحویل</legend>
        <div className="stack" style={{ gap: 'var(--space-1)' }}>
          {Object.entries(MODE_FA).filter(([k]) => (k !== 'in_person_pickup' || o.pickup_enabled) && (k !== 'platform_fulfilment' || v.delivery_modes.includes(k))).map(([k, l]) => (
            <label key={k} className="vp-check"><input type="checkbox" checked={v.delivery_modes.includes(k)} onChange={() => toggle(k)} />{l}</label>
          ))}
          <small className="muted">هزینه، زمان و شرایط ارسال را در صفحهٔ «روش‌های ارسال» می‌نویسید. «ارسال یکجا توسط فروشگاه» پس از تأیید و فعال‌سازی توسط فروشگاه قابل انتخاب است.</small>
        </div>
      </fieldset>
      <fieldset className="full vp-form vp-fieldset" disabled={locked}>
        {v.delivery_modes.includes('vendor_direct') && (
          <div className="full"><label className="label" htmlFor="cov">شهرهای تحت پوشش ارسال</label>
            <CityChips id="cov" value={v.coverage_cities} onChange={(c) => setV({ ...v, coverage_cities: c })} /></div>
        )}
        {v.delivery_modes.includes('in_person_pickup') && (
          <>
            <div className="full"><label className="label" htmlFor="pk">نشانی تحویل حضوری</label>
              <textarea id="pk" className="input" rows={2} value={v.pickup_address} onChange={(e) => setV({ ...v, pickup_address: e.target.value })} required aria-describedby="pk-h" />
              <small id="pk-h" className="muted">این نشانی به خریدارانی که تحویل حضوری را انتخاب کنند نمایش داده می‌شود.</small></div>
            <div><label className="label" htmlFor="pkp">کد پستی محل تحویل</label><input id="pkp" className="input" dir="ltr" inputMode="numeric" maxLength={10} value={v.pickup_postal_code || ''} onChange={(e) => setV({ ...v, pickup_postal_code: e.target.value })} required={st.profile.status !== 'approved'} /></div>
          </>
        )}
        <div className="full"><label className="label" htmlFor="sh">توضیح ارسال <span className="muted">(اختیاری)</span></label>
          <textarea id="sh" className="input" rows={2} value={v.shipping_note_fa} onChange={(e) => setV({ ...v, shipping_note_fa: e.target.value })} placeholder="مثلاً زمان آماده‌سازی یا روزهای ارسال" /></div>
      </fieldset>
      <div className="full"><Msg kind="err" text={s.err} /></div>
      <Actions busy={s.busy} locked={locked} />
    </form>
  );
}

export function SubmitOnboarding({ st, onState }: Pick<StepProps, 'st' | 'onState'>) {
  const s = useSave(onState);
  const p = st.profile;
  if (p.status !== 'draft' && p.status !== 'needs_changes') return null;
  return (
    <section className="card stack">
      <Msg kind="err" text={s.err} />
      <div><button type="button" className="btn" disabled={!st.can_submit || s.busy}
        onClick={() => s.run(() => vapi<Onboarding>('/me/onboarding/submit', { method: 'POST' }))}>
        {s.busy ? 'در حال ارسال…' : 'ارسال برای بررسی'}
      </button></div>
      {!st.can_submit && <small className="muted">برای ارسال، همهٔ بخش‌ها باید کامل باشند.</small>}
    </section>
  );
}

