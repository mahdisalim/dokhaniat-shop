'use client';
import ResponsiveTable from '@/components/admin/ResponsiveTable';
import JalaliDateInput from '@/components/admin/JalaliDateInput';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { formatJalali } from '@/lib/i18n';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import PlatformStoreToggle from '@/components/vendors/PlatformStoreToggle';
import FulfilmentToggle from '@/components/vendors/FulfilmentToggle';
import ActionDialog from '@/components/admin/ActionDialog';
import PrivateThumb from '@/components/vendors/PrivateThumb';
import {
  AUDIT_FA, Decision, jalaliDate, MODE_FA, privateFileUrl, SALES_FA, SECTION_KEYS, SectionKey, VDoc, VendorOnboarding,
  VENDOR_STATUS_FA, vendorErr, VLicense,
} from '@/lib/vendors';

type Offer = { id: number; price_toman: number; stock: number; reserved: number; is_active: boolean; fulfillment_modes: string[]; sale_mode: string; product: { id: number; name_fa: string; sku: string } };
type Sub = { id: number; order_id: number; status: string; status_fa: string; payment_status: string; fulfillment_mode: string; subtotal_toman: number; tracking_code: string | null; created_at: string | null; items: { name_fa: string; qty: number }[] };
type Detail = { product_requests: { id: number; name_fa: string; status: string }[]; offers: Offer[]; suborders: Sub[] };
const fmt = (n: number) => `${Number(n || 0).toLocaleString('fa-IR')} تومان`;
const kb = (n: number) => (n >= 1048576 ? `${(n / 1048576).toLocaleString('fa-IR', { maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.round(n / 1024)).toLocaleString('fa-IR')} KB`);

type Pending =
  | { kind: 'section'; key: SectionKey; decision: Decision }
  | { kind: 'license'; lic: VLicense; decision: Decision }
  | { kind: 'doc'; doc: VDoc; decision: Decision }
  | { kind: 'fix'; lic: VLicense }
  | { kind: 'vendor'; action: 'request-changes' | 'approve' | 'reject' | 'suspend' | 'reactivate' };

const VENDOR_ACTIONS = {
  'request-changes': { title: 'ارسال برای اصلاح', body: 'فروشنده موارد ردشده و دلیل‌ها را در پنل می‌بیند، اصلاح می‌کند و دوباره می‌فرستد. بخش‌های تأییدشده قفل می‌مانند.', label: 'ارسال برای اصلاح', note: 'optional' as const, danger: false },
  approve: { title: 'تأیید نهایی فروشنده', body: 'همهٔ بخش‌ها و مدارکی که رد نشده‌اند تأیید می‌شوند، فروشگاه در کاتالوگ فعال می‌شود و نقش «فروشنده» به حساب کاربر داده می‌شود.', label: 'تأیید و فعال‌سازی', note: 'optional' as const, danger: false },
  reject: { title: 'رد نهایی درخواست', body: 'درخواست بسته می‌شود و فروشنده نمی‌تواند دوباره ارسال کند. برای اصلاح‌پذیر بودن از «ارسال برای اصلاح» استفاده کنید.', label: 'رد درخواست', note: 'required' as const, danger: true },
  suspend: { title: 'تعلیق فروشنده', body: 'پیشنهادهای این فروشنده از فروشگاه برداشته می‌شود و دسترسی فروش قطع می‌شود. سفارش‌های باز باقی می‌مانند.', label: 'تعلیق', note: 'required' as const, danger: true },
  reactivate: { title: 'فعال‌سازی مجدد', body: 'اگر مجوزهای الزامی معتبر باشند، فروشگاه و پیشنهادهای فعال دوباره نمایش داده می‌شوند.', label: 'فعال‌سازی', note: undefined, danger: false },
};

function ReviewBadge({ review, fa }: { review: string | null; fa?: string }) {
  if (!review) return <span className="rv-pill draft">بررسی نشده</span>;
  return <span className={`rv-pill ${review === 'pending' ? 'submitted' : review}`}>{fa || review}</span>;
}

function Field({ k, v, ltr }: { k: string; v?: React.ReactNode; ltr?: boolean }) {
  return <div className="rv-field"><dt>{k}</dt><dd dir={ltr ? 'ltr' : undefined}>{v === undefined || v === null || v === '' ? '—' : v}</dd></div>;
}

export default function AdminVendorDetail() {
  const { ready } = useRequireAdmin();
  const { id } = useParams<{ id: string }>();
  const [ob, setOb] = useState<VendorOnboarding | null>(null);
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [note, setNote] = useState('');
  const [fix, setFix] = useState({ number: '', expires_at: '' });
  const [busy, setBusy] = useState(false);
  const [revealed, setRevealed] = useState<Record<string, string>>({});
  const [logo, setLogo] = useState('');

  const load = useCallback(() => {
    api<VendorOnboarding>(`/vendor/admin/vendors/${id}/onboarding`).then(setOb).catch((e) => setErr(vendorErr(e)));
    api<Detail>(`/vendor/admin/vendors/${id}`).then(setD).catch(() => setD({ product_requests: [], offers: [], suborders: [] }));
  }, [id]);
  useEffect(() => { if (ready) load(); }, [ready, load]);
  useEffect(() => {
    let u = '';
    if (ob?.store.logo_url) privateFileUrl(ob.store.logo_url).then((x) => { u = x; setLogo(x); }).catch(() => undefined);
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [ob?.store.logo_url]);

  function ask(p: Pending) {
    setNote(''); setErr(''); setOk('');
    if (p.kind === 'fix') setFix({ number: p.lic.number, expires_at: p.lic.expires_at || '' });
    setPending(p);
  }
  async function run() {
    if (!pending || !ob) return;
    const vid = ob.profile.id;
    setBusy(true);
    try {
      let path = ''; let method = 'POST'; let body: unknown = {};
      if (pending.kind === 'section') { path = `/vendor/admin/vendors/${vid}/sections/${pending.key}`; body = { decision: pending.decision, reason: note }; }
      if (pending.kind === 'license') { path = `/vendor/admin/licenses/${pending.lic.id}/decision`; body = { decision: pending.decision, reason: note }; }
      if (pending.kind === 'doc') { path = `/vendor/admin/documents/${pending.doc.id}/decision`; body = { decision: pending.decision, reason: note }; }
      if (pending.kind === 'fix') { path = `/vendor/admin/licenses/${pending.lic.id}`; method = 'PATCH'; body = { number: fix.number, expires_at: fix.expires_at || null }; }
      if (pending.kind === 'vendor') { path = `/vendor/admin/vendors/${vid}/${pending.action}`; body = pending.action === 'reactivate' ? undefined : { note }; }
      const next = await api<VendorOnboarding>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
      setOb(next); setPending(null); setOk('ثبت شد');
      if (pending.kind === 'vendor') load();
    } catch (e) { setErr(vendorErr(e)); setPending(null); } finally { setBusy(false); }
  }
  async function reveal(field: 'national_id' | 'iban') {
    if (!ob) return;
    try { const r = await api<{ value: string }>(`/vendor/admin/vendors/${ob.profile.id}/reveal`, { method: 'POST', body: JSON.stringify({ field }) }); setRevealed({ ...revealed, [field]: r.value }); load(); }
    catch (e) { setErr(vendorErr(e)); }
  }

  if (!ready) return null;
  if (!ob) return <div className="stack"><Link href="/vendors" className="muted">→ فروشندگان</Link>{err ? <div className="card" role="alert">{err}</div> : <p className="muted">در حال بارگذاری…</p>}</div>;
  const p = ob.profile;
  const reviewing = p.status === 'submitted';
  const licReviewable = p.status === 'submitted' || p.status === 'approved';
  const anyRejected = SECTION_KEYS.some((k) => ob.sections[k].review === 'rejected')
    || ob.licenses.some((l) => l.status === 'rejected') || ob.documents.some((x) => x.status === 'rejected' && x.has_file);

  const sectionHead = (k: SectionKey) => {
    const s = ob.sections[k];
    return (
      <div className="rv-sec-head">
        <h2>{s.label_fa}</h2>
        <ReviewBadge review={s.review} fa={s.review_fa} />
        {!s.complete && <span className="rv-pill rejected">ناقص: {s.missing.join('، ')}</span>}
        {reviewing && (
          <div className="rv-decide" role="group" aria-label={`تصمیم دربارهٔ ${s.label_fa}`}>
            <button type="button" className={`btn sm ${s.review === 'approved' ? '' : 'secondary'}`} aria-pressed={s.review === 'approved'} onClick={() => ask({ kind: 'section', key: k, decision: 'approved' })}>تأیید</button>
            <button type="button" className={`btn sm ${s.review === 'rejected' ? 'danger' : 'secondary'}`} aria-pressed={s.review === 'rejected'} onClick={() => ask({ kind: 'section', key: k, decision: 'rejected' })}>رد + دلیل</button>
          </div>
        )}
        {s.review === 'rejected' && s.reason && <p className="rv-reason">دلیل: {s.reason}</p>}
      </div>
    );
  };

  const docRow = (x: VDoc) => (
    <li key={x.id} className={`rv-doc ${x.status}`}>
      <PrivateThumb doc={x} />
      <div className="rv-doc-meta">
        <b>{x.original_name || x.title}</b>
        <small className="muted">{x.mime} · {kb(x.size_bytes)} · {x.created_at ? formatJalali(x.created_at) : ''}</small>
        <span><span className={`rv-pill ${x.status}`}>{x.status_fa}</span>{x.reject_reason && <small className="rv-reason"> {x.reject_reason}</small>}</span>
      </div>
      {licReviewable && x.has_file && (
        <div className="rv-decide" role="group" aria-label={`تصمیم دربارهٔ ${x.original_name || x.title}`}>
          <button type="button" className="btn sm secondary" disabled={x.status === 'approved'} onClick={() => ask({ kind: 'doc', doc: x, decision: 'approved' })}>تأیید</button>
          <button type="button" className="btn sm secondary" disabled={x.status === 'rejected'} onClick={() => ask({ kind: 'doc', doc: x, decision: 'rejected' })}>رد</button>
        </div>
      )}
    </li>
  );

  const dialog = (() => {
    if (!pending) return null;
    if (pending.kind === 'vendor') {
      const m = VENDOR_ACTIONS[pending.action];
      return { title: `${m.title}: ${p.shop_name_fa}`, body: m.body, label: m.label, danger: m.danger, note: m.note, noteLabel: 'یادداشت برای فروشنده' };
    }
    if (pending.kind === 'fix') return { title: `اصلاح مجوز ${pending.lic.type_fa}`, body: 'فقط برای اصلاح خطای ورود داده؛ تغییر در گزارش رویدادها ثبت می‌شود.', label: 'ذخیره', danger: false, note: undefined, noteLabel: '' };
    const what = pending.kind === 'section' ? `بخش «${ob.sections[pending.key].label_fa}»` : pending.kind === 'license' ? `مجوز «${pending.lic.type_fa}»` : `مدرک «${pending.doc.original_name || pending.doc.title}»`;
    return pending.decision === 'approved'
      ? { title: `تأیید ${what}`, body: '', label: 'تأیید', danger: false, note: undefined, noteLabel: '' }
      : { title: `رد ${what}`, body: 'دلیل را دقیق بنویسید؛ فروشنده همین متن را می‌بیند.', label: 'رد', danger: true, note: 'required' as const, noteLabel: 'دلیل رد' };
  })();

  return (
    <div className="stack rv">
      <Link href="/vendors" className="muted">→ فروشندگان</Link>
      <div className="rv-head">
        <div className="rv-logo">{logo ? <img src={logo} alt={`لوگوی ${p.shop_name_fa}`} /> : <span aria-hidden="true">{p.shop_name_fa.slice(0, 1)}</span>}</div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <h1 style={{ margin: 0 }}>{p.shop_name_fa}</h1>
          <div className="row" style={{ gap: 6 }}>
            <span className={`rv-pill ${p.status}`}>{VENDOR_STATUS_FA[p.status] || p.status}</span>
            {ob.selling_blocked_reason && <span className="rv-pill rejected">فروش متوقف: {ob.selling_blocked_fa}</span>}
            {p.status === 'approved' && ob.can_sell && <span className="rv-pill approved">در حال فروش</span>}
            <span className="muted" style={{ fontSize: 13 }} dir="ltr">{p.slug}</span>
            {(p.review_round || 0) > 0 && <span className="muted" style={{ fontSize: 13 }}>دور بررسی {(p.review_round || 0).toLocaleString('fa-IR')}</span>}
          </div>
        </div>
      </div>
      {p.admin_note && <div className="card"><b>یادداشت مدیر:</b> {p.admin_note}</div>}
      {err && <div className="card rv-alert" role="alert">{err}</div>}
      {ok && <div className="sr-only" role="status">{ok}</div>}

      <div className="card rv-bar">
        {reviewing && <p className="muted" style={{ margin: 0 }}>هر بخش یا مدرک را تأیید یا با دلیل رد کنید. اگر موردی رد شد «ارسال برای اصلاح»، وگرنه «تأیید نهایی».</p>}
        {p.status === 'needs_changes' && <p className="muted" style={{ margin: 0 }}>منتظر اصلاح و ارسال دوبارهٔ فروشنده.</p>}
        {p.status === 'draft' && <p className="muted" style={{ margin: 0 }}>فروشنده هنوز اطلاعات را کامل و ارسال نکرده است.</p>}
        <div className="row" style={{ gap: 8 }}>
          {reviewing && <button type="button" className="btn secondary" disabled={!anyRejected} title={anyRejected ? undefined : 'اول موردی را رد کنید'} onClick={() => ask({ kind: 'vendor', action: 'request-changes' })}>ارسال برای اصلاح</button>}
          {reviewing && <button type="button" className="btn" disabled={SECTION_KEYS.some((k) => ob.sections[k].review === 'rejected')} onClick={() => ask({ kind: 'vendor', action: 'approve' })}>تأیید نهایی</button>}
          {(reviewing || p.status === 'needs_changes') && <button type="button" className="btn danger" onClick={() => ask({ kind: 'vendor', action: 'reject' })}>رد درخواست</button>}
          {p.status === 'approved' && <button type="button" className="btn danger" onClick={() => ask({ kind: 'vendor', action: 'suspend' })}>تعلیق</button>}
          {p.status === 'suspended' && <button type="button" className="btn" onClick={() => ask({ kind: 'vendor', action: 'reactivate' })}>فعال‌سازی مجدد</button>}
        </div>
      </div>

      <section className="card rv-sec" aria-label="هویت">
        {sectionHead('identity')}
        <dl className="rv-grid">
          <Field k="نوع" v={ob.identity.entity_type === 'company' ? 'حقوقی (شرکت)' : ob.identity.entity_type === 'person' ? 'حقیقی' : ''} />
          <Field k="نام" v={`${ob.identity.first_name} ${ob.identity.last_name}`.trim()} />
          <Field k="کد ملی" ltr v={ob.identity.national_id_set ? <>{revealed.national_id || ob.identity.national_id_masked} {!revealed.national_id && <button type="button" className="btn ghost sm" onClick={() => reveal('national_id')}>نمایش (ثبت در گزارش)</button>}</> : ''} />
          {ob.identity.entity_type === 'company' && <>
            <Field k="نام شرکت" v={ob.identity.company_name} />
            <Field k="شناسهٔ ملی شرکت" ltr v={ob.identity.company_national_id} />
            <Field k="شمارهٔ ثبت" ltr v={ob.identity.company_reg_no} />
          </>}
        </dl>
      </section>

      <section className="card rv-sec" aria-label="فروشگاه">
        {sectionHead('store')}
        {ob.postal_warnings.length > 0 && <p className="rv-reason" role="status">یادآوری کد پستی: {ob.postal_warnings.join('؛ ')}. این هشدار به‌تنهایی فروشگاه فعال را مسدود نمی‌کند.</p>}
        <dl className="rv-grid">
          <Field k="نام فروشگاه" v={ob.store.shop_name_fa} />
          <Field k="موبایل" ltr v={ob.store.phone} />
          <Field k="تلفن ثابت" ltr v={ob.store.landline} />
          <Field k="ایمیل" ltr v={ob.store.email} />
          <Field k="شهر" v={ob.store.city} />
          <Field k="نشانی" v={ob.store.address} />
          <Field k="کد پستی فروشگاه" ltr v={ob.store.postal_code} />
          <Field k="انبار" v={ob.store.warehouse ? `${ob.store.warehouse.city} — ${ob.store.warehouse.address}${ob.store.warehouse.postal_code ? ` (کد پستی ${ob.store.warehouse.postal_code})` : ''}` : ''} />
          <Field k="دربارهٔ فروشگاه" v={ob.store.description_fa} />
        </dl>
      </section>

      <section className="card rv-sec" aria-label="مجوزها و مدارک">
        {sectionHead('licenses')}
        {ob.license_types.filter((t) => t.required && !ob.licenses.some((l) => l.type === t.key)).map((t) => (
          <p key={t.key} className="rv-reason">مجوز الزامی «{t.label_fa}» ثبت نشده است.</p>
        ))}
        <ul className="rv-list">
          {ob.licenses.map((l) => (
            <li key={l.id} className={`rv-lic ${l.status}`}>
              <div className="rv-lic-head">
                <div>
                  <b>{l.type_fa}</b> {l.required && <span className="rv-pill needs_changes">الزامی</span>}
                  <div className="muted" style={{ fontSize: 13 }}>شماره <span dir="ltr">{l.number}</span>{l.issuer ? ` · ${l.issuer}` : ''}</div>
                  <div className={`rv-exp ${l.days_left !== null && l.days_left < 0 ? 'expired' : l.days_left !== null && l.days_left <= 30 ? 'soon' : ''}`}>
                    انقضا: {jalaliDate(l.expires_at)}{l.days_left !== null && ` (${l.days_left < 0 ? 'منقضی' : `${l.days_left.toLocaleString('fa-IR')} روز مانده`})`}
                  </div>
                </div>
                <span className={`rv-pill ${l.status}`}>{l.status_fa}</span>
              </div>
              {l.reject_reason && <p className="rv-reason">دلیل رد: {l.reject_reason}</p>}
              <ul className="rv-list">{l.documents.map(docRow)}{!l.documents.length && <li className="rv-reason">فایلی بارگذاری نشده است.</li>}</ul>
              <div className="row" style={{ gap: 6 }}>
                {licReviewable && <button type="button" className="btn sm secondary" disabled={l.status === 'approved'} onClick={() => ask({ kind: 'license', lic: l, decision: 'approved' })}>تأیید مجوز</button>}
                {licReviewable && <button type="button" className="btn sm secondary" disabled={l.status === 'rejected'} onClick={() => ask({ kind: 'license', lic: l, decision: 'rejected' })}>رد مجوز</button>}
                <button type="button" className="btn sm ghost" onClick={() => ask({ kind: 'fix', lic: l })}>اصلاح شماره / تاریخ</button>
              </div>
            </li>
          ))}
          {ob.documents.filter((x) => !x.license_id).length > 0 && (
            <li className="rv-lic"><b>سایر مدارک</b><ul className="rv-list">{ob.documents.filter((x) => !x.license_id).map(docRow)}</ul></li>
          )}
        </ul>
      </section>

      <section className="card rv-sec" aria-label="اطلاعات مالی">
        {sectionHead('finance')}
        <dl className="rv-grid">
          <Field k="شبا" ltr v={ob.finance.iban_set ? <>{revealed.iban || ob.finance.iban_masked} {!revealed.iban && <button type="button" className="btn ghost sm" onClick={() => reveal('iban')}>نمایش (ثبت در گزارش)</button>}</> : ''} />
          <Field k="صاحب حساب" v={ob.finance.holder_name} />
          <Field k="بانک" v={ob.finance.bank_name} />
        </dl>
      </section>

      <section className="card rv-sec" aria-label="شیوهٔ فروش و ارسال">
        {sectionHead('operations')}
        <dl className="rv-grid">
          <Field k="نوع فروش" v={SALES_FA[ob.operations.sales_mode] || ob.operations.sales_mode} />
          <Field k="روش‌های تحویل" v={ob.operations.delivery_modes.map((m) => MODE_FA[m] || m).join('، ')} />
          <Field k="شهرهای تحت پوشش" v={ob.operations.coverage_cities.join('، ')} />
          <Field k="نشانی تحویل حضوری" v={ob.operations.pickup_address} />
          <Field k="کد پستی تحویل حضوری" ltr v={ob.operations.pickup_postal_code} />
          <Field k="توضیح ارسال" v={ob.operations.shipping_note_fa} />
        </dl>
      </section>

      {p.catalog_vendor_id ? <PlatformStoreToggle key={p.catalog_vendor_id} catalogVendorId={p.catalog_vendor_id} /> : null}
      {p.catalog_vendor_id ? <FulfilmentToggle catalogVendorId={p.catalog_vendor_id} /> : null}

      {d && p.catalog_vendor_id && (
        <>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>پیشنهادها ({d.offers.length.toLocaleString('fa-IR')})</h2>
          <div className="table-wrap"><ResponsiveTable className="table">
            <thead><tr><th>کالا</th><th>قیمت</th><th>موجودی</th><th>رزرو</th><th>تحویل</th><th>وضعیت</th></tr></thead>
            <tbody>{d.offers.map((o) => (
              <tr key={o.id}><td>{o.product?.name_fa}<div className="muted" dir="ltr" style={{ fontSize: 12 }}>{o.product?.sku}</div></td><td>{fmt(o.price_toman)}</td><td>{o.stock}</td><td>{o.reserved}</td>
                <td>{o.fulfillment_modes.map((m) => MODE_FA[m]).join('، ')}</td><td>{o.is_active ? 'فعال' : 'غیرفعال'}</td></tr>))}
              {d.offers.length === 0 && <tr><td colSpan={6} className="muted">پیشنهادی نیست</td></tr>}</tbody>
          </ResponsiveTable></div>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>زیرسفارش‌ها ({d.suborders.length.toLocaleString('fa-IR')})</h2>
          <div className="table-wrap"><ResponsiveTable className="table">
            <thead><tr><th>زیرسفارش</th><th>سفارش</th><th>اقلام</th><th>مبلغ</th><th>تحویل</th><th>پرداخت</th><th>وضعیت</th><th>رهگیری</th></tr></thead>
            <tbody>{d.suborders.map((s) => (
              <tr key={s.id}><td>#{s.id}</td><td><Link href={`/orders/${s.order_id}`} style={{ textDecoration: 'underline' }}>#{s.order_id}</Link></td>
                <td>{s.items.map((i) => `${i.name_fa} × ${i.qty}`).join('، ')}</td><td>{fmt(s.subtotal_toman)}</td><td>{MODE_FA[s.fulfillment_mode]}</td>
                <td>{s.payment_status === 'paid' ? 'پرداخت‌شده' : 'در انتظار'}</td><td>{s.status_fa}</td><td dir="ltr">{s.tracking_code || '—'}</td></tr>))}
              {d.suborders.length === 0 && <tr><td colSpan={8} className="muted">زیرسفارشی نیست</td></tr>}</tbody>
          </ResponsiveTable></div>
        </>
      )}

      <section className="card rv-sec" aria-labelledby="audit-h">
        <h2 id="audit-h">گزارش رویدادها</h2>
        <ol className="rv-audit">
          {ob.audit.map((a) => (
            <li key={a.id}>
              <time>{a.created_at ? formatJalali(a.created_at) : ''}</time>
              <b>{AUDIT_FA[a.action] || a.action}</b>
              <span className="muted">{a.actor_role === 'system' || !a.actor_user_id ? 'سیستم' : `${a.actor_role.includes('admin') ? 'مدیر' : 'فروشنده'} #${a.actor_user_id}`}</span>
              {typeof a.diff.reason === 'string' && a.diff.reason && <span className="rv-reason">{a.diff.reason}</span>}
              {typeof a.diff.note === 'string' && a.diff.note && <span className="muted">«{a.diff.note}»</span>}
              {typeof a.diff.section === 'string' && <span className="muted">{ob.sections[a.diff.section as SectionKey]?.label_fa}</span>}
            </li>
          ))}
          {!ob.audit.length && <li className="muted">رویدادی ثبت نشده است.</li>}
        </ol>
      </section>

      {d && d.product_requests.length > 0 && (
        <div className="card stack"><b>درخواست‌های کالا</b>
          {d.product_requests.map((x) => <div key={x.id}>{x.name_fa} — {x.status}</div>)}
          <Link href="/vendor-requests" className="btn sm secondary">بررسی درخواست‌ها</Link></div>
      )}

      {pending && dialog && (
        <ActionDialog open title={dialog.title} body={dialog.body || undefined} confirmLabel={dialog.label} danger={dialog.danger}
          note={note} onNote={dialog.note ? setNote : undefined} noteRequired={dialog.note === 'required'} noteLabel={dialog.noteLabel}
          busy={busy} confirmDisabled={pending.kind === 'fix' && !fix.number.trim()} onConfirm={run} onClose={() => setPending(null)}>
          {pending.kind === 'fix' && (
            <>
              <div><label className="label" htmlFor="fx-n">شمارهٔ مجوز</label><input id="fx-n" className="input" dir="ltr" value={fix.number} onChange={(e) => setFix({ ...fix, number: e.target.value })} /></div>
              <JalaliDateInput label="تاریخ انقضا" value={fix.expires_at} onChange={(expires_at) => setFix({ ...fix, expires_at })} />
              <small className="muted">مقدار ارسالی به سرویس به قالب ISO میلادی می‌ماند.</small>
            </>
          )}
        </ActionDialog>
      )}
    </div>
  );
}
