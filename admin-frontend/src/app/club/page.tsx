'use client';

import { api } from '@/lib/api';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { useToast } from '@/context/ToastContext';
import { useConfirm } from '@/context/ConfirmContext';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';
import { useEffect, useState } from 'react';

type Settings = { enabled: boolean; club_title_fa: string; earn_every_toman: number | null; earn_points: number | null; points_cap_per_order: number | null; return_window_days: number | null; expiry_days: number | null; expiry_notice_enabled: boolean; expiry_notice_days: number | null; terms_text_fa: string; wholesale_tiers_enabled: boolean; wholesale_window_days: number; payment_grace_seconds: number };
type B2B = { enabled: boolean; toman_per_point: number | null; cap_per_order: number | null; quote_earn: boolean; points_per_order: number | null; return_window_days: number | null };
type Mission = { id: number; type: string; params: Record<string, unknown>; points: number; claim_days: number; yearly_cap: number | null; is_active: boolean; starts_at: string | null; ends_at: string | null };
type Plan = { id: number; code: string; title_fa: string; active: boolean; featured: boolean; trial_days: number; description_fa: string };
type Price = { id: number | null; level_id: number; duration_months: number; price_toman: number; discount_type: string; discount_value: number; discount_starts_at: string | null; discount_ends_at: string | null; active: boolean };
type Subscription = { id: number; user_id: number; level_id: number; status: string; source: string; starts_at: string; ends_at: string };
type WholesaleTier = { id: number; name_fa: string; min_spend_toman: number; discount_percent: number; discount_cap_toman: number | null; active: boolean; sort_order: number };
const base = '/club/admin/club';

export default function ClubAdminPage() {
  const confirm = useConfirm();
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [b2b, setB2B] = useState<B2B | null>(null);
  const [missions, setMissions] = useState<Mission[]>([]);
  const [wholesaleTiers, setWholesaleTiers] = useState<WholesaleTier[]>([]);
  const [wholesaleTier, setWholesaleTier] = useState({ name_fa: '', min_spend_toman: 0, discount_percent: 0, discount_cap_toman: '', sort_order: 0 });
  const [plans, setPlans] = useState<Plan[]>([]);
  const [subscriptions, setSubscriptions] = useState<Subscription[]>([]);
  const [subscriptionQuery, setSubscriptionQuery] = useState('');
  const [grant, setGrant] = useState({ user_id: '', plan_id: '', days: 30, reason: '' });
  const [prices, setPrices] = useState<Price[]>([]);
  const [selectedPlan, setSelectedPlan] = useState('');
  const [planForm, setPlanForm] = useState({ code: '', title_fa: '', description_fa: '', trial_days: 0 });
  const [busy, setBusy] = useState(false);
  const [mission, setMission] = useState({ type: 'first_order', points: 0, claim_days: 0, yearly_cap: '', params: '{}' });
  async function refresh() {
    const [s, b, m, p] = await Promise.all([
      api<Settings>(`${base}/settings`), api<B2B>(`${base}/b2b-points-settings`), api<Mission[]>(`${base}/missions`), api<Plan[]>(`${base}/plan-levels`),
    ]);
    setSettings(s); setB2B(b); setMissions(m); setPlans(p);
    setWholesaleTiers(await api<WholesaleTier[]>(`${base}/wholesale-tiers`));
    if (!selectedPlan && p.length) setSelectedPlan(String(p[0].id));
  }
  useEffect(() => { if (ready) refresh().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line
  useEffect(() => { if (selectedPlan) api<Price[]>(`${base}/plan-levels/${selectedPlan}/prices`).then(setPrices).catch((e) => toast.push(String(e.message || e), 'danger')); }, [selectedPlan]); // eslint-disable-line
  useEffect(() => { if (ready) api<Subscription[]>(`${base}/subscriptions?limit=100`).then(setSubscriptions).catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line

  async function save(path: string, value: unknown) {
    setBusy(true);
    try { await api(`${base}/${path}`, { method: 'PUT', body: JSON.stringify(value) }); toast.push('ذخیره شد', 'ok'); await refresh(); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }
  async function addMission(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try {
      await api(`${base}/missions`, { method: 'POST', body: JSON.stringify({ ...mission, points: Number(mission.points), claim_days: Number(mission.claim_days), yearly_cap: mission.yearly_cap ? Number(mission.yearly_cap) : null, params: JSON.parse(mission.params), is_active: false }) });
      setMission({ type: 'first_order', points: 0, claim_days: 0, yearly_cap: '', params: '{}' }); toast.push('مأموریت ساخته شد', 'ok'); await refresh();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setBusy(false); }
  }
  async function addPlan(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try { const row = await api<Plan>(`${base}/plan-levels`, { method: 'POST', body: JSON.stringify({ ...planForm, active: false, featured: false }) }); setPlanForm({ code: '', title_fa: '', description_fa: '', trial_days: 0 }); await refresh(); setSelectedPlan(String(row.id)); toast.push('سطح اشتراک ساخته شد', 'ok'); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }
  async function savePrices() {
    setBusy(true);
    try { await api(`${base}/plan-levels/${selectedPlan}/prices`, { method: 'PUT', body: JSON.stringify(prices.map(({ duration_months, price_toman, discount_type, discount_value, discount_starts_at, discount_ends_at, active }) => ({ duration_months, price_toman, discount_type, discount_value, discount_starts_at, discount_ends_at, active }))) }); toast.push('ماتریس قیمت ذخیره شد', 'ok'); await refresh(); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }
  async function searchSubscriptions(e: React.FormEvent) {
    e.preventDefault();
    const query = subscriptionQuery.trim();
    setSubscriptions(await api<Subscription[]>(`${base}/subscriptions?limit=100${query ? `&q=${encodeURIComponent(query)}` : ''}`));
  }
  async function addWholesaleTier(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try {
      await api(`${base}/wholesale-tiers`, { method: 'POST', body: JSON.stringify({ ...wholesaleTier,
        min_spend_toman: Number(wholesaleTier.min_spend_toman), discount_percent: Number(wholesaleTier.discount_percent),
        discount_cap_toman: wholesaleTier.discount_cap_toman ? Number(wholesaleTier.discount_cap_toman) : null, active: false }) });
      setWholesaleTier({ name_fa: '', min_spend_toman: 0, discount_percent: 0, discount_cap_toman: '', sort_order: 0 }); await refresh();
      toast.push('سطح عمده ساخته شد و تا فعال‌سازی تخفیف نمی‌دهد', 'ok');
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }
  async function updateWholesaleTier(row: WholesaleTier, values: Partial<WholesaleTier>) {
    try { await api(`${base}/wholesale-tiers/${row.id}`, { method: 'PATCH', body: JSON.stringify(values) }); await refresh(); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); }
  }
  async function grantSubscription(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try { await api(`${base}/subscriptions/grant`, { method: 'POST', body: JSON.stringify({ ...grant, user_id: Number(grant.user_id), plan_id: Number(grant.plan_id), days: Number(grant.days) }) }); toast.push('اشتراک دستی ثبت شد', 'ok'); setGrant({ ...grant, user_id: '', reason: '' }); setSubscriptions(await api<Subscription[]>(`${base}/subscriptions?limit=100`)); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }
  if (!ready) return <p className="muted">در حال بررسی دسترسی…</p>;
  if (!settings || !b2b) return <div className="stack"><h1>باشگاه مشتریان و اشتراک‌ها</h1><p>در حال بارگذاری تنظیمات…</p></div>;
  return <div className="stack fade-up">
    <h1 style={{ margin: 0 }}>باشگاه مشتریان و اشتراک‌ها</h1>
    <p className="muted">تنظیم برنامهٔ امتیاز، اشتراک‌های مشتری و تعریف مأموریت. مأموریت‌های اجرایی در فاز بعد فعال می‌شوند.</p>
    <section className="card stack"><h2>تنظیم باشگاه مشتریان</h2>
      <label className="row"><input type="checkbox" checked={settings.enabled} onChange={(e) => setSettings({ ...settings, enabled: e.target.checked })} /> فعال‌سازی باشگاه</label>
      <label className="label">عنوان باشگاه<input className="input" value={settings.club_title_fa || ''} onChange={(e) => setSettings({ ...settings, club_title_fa: e.target.value })} /></label>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <label className="label">هر چند تومان<MoneyInput ariaLabel="مبلغ خرید به ازای هر بازهٔ امتیاز، تومان" min={1} value={settings.earn_every_toman} onChange={(value) => setSettings({ ...settings, earn_every_toman: value })} /></label>
        <label className="label">امتیاز هر بازه<NumberInput ariaLabel="امتیاز هر بازه" min={1} value={settings.earn_points} onChange={(value) => setSettings({ ...settings, earn_points: value })} /></label>
        <label className="label">سقف امتیاز سفارش<NumberInput ariaLabel="سقف امتیاز هر سفارش" min={0} value={settings.points_cap_per_order} onChange={(value) => setSettings({ ...settings, points_cap_per_order: value })} /></label>
        <label className="label">مهلت مرجوعی (روز)<NumberInput ariaLabel="مهلت مرجوعی به روز" min={0} value={settings.return_window_days} onChange={(value) => setSettings({ ...settings, return_window_days: value })} /></label>
        <label className="label">انقضای امتیاز (روز)<NumberInput ariaLabel="انقضای امتیاز به روز" min={1} value={settings.expiry_days} onChange={(value) => setSettings({ ...settings, expiry_days: value })} /></label>
      <label className="label">مهلت تأیید پرداخت از درگاه (ثانیه، صفر یعنی بدون مهلت اضافه)<NumberInput ariaLabel="مهلت تأیید پرداخت از درگاه به ثانیه" min={0} value={settings.payment_grace_seconds} onChange={(value) => setSettings({ ...settings, payment_grace_seconds: value ?? 0 })} /></label>
        <label className="label">یادآوری پیش از انقضا (روز)<NumberInput ariaLabel="یادآوری پیش از انقضا به روز" min={1} value={settings.expiry_notice_days} onChange={(value) => setSettings({ ...settings, expiry_notice_days: value })} /></label>
      </div>
      <label className="row"><input type="checkbox" checked={settings.expiry_notice_enabled} onChange={(e) => setSettings({ ...settings, expiry_notice_enabled: e.target.checked })} /> ارسال یادآوری انقضا</label>
      <label className="label">شرایط استفاده<textarea className="input" rows={4} value={settings.terms_text_fa || ''} onChange={(e) => setSettings({ ...settings, terms_text_fa: e.target.value })} /></label>
      <button className="btn" disabled={busy} onClick={() => save('settings', settings)}>ذخیره تنظیمات</button>
    </section>
    <section className="card stack"><h2>امتیاز خرید عمده</h2>
      <label className="row"><input type="checkbox" checked={b2b.enabled} onChange={(e) => setB2B({ ...b2b, enabled: e.target.checked })} /> فعال‌سازی امتیاز عمده</label>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <label className="label">تومان برای هر امتیاز<MoneyInput ariaLabel="مبلغ تومان به ازای هر امتیاز عمده" min={1} value={b2b.toman_per_point} onChange={(value) => setB2B({ ...b2b, toman_per_point: value })} /></label>
        <label className="label">سقف هر سفارش<NumberInput ariaLabel="سقف امتیاز عمده برای هر سفارش" min={0} value={b2b.cap_per_order} onChange={(value) => setB2B({ ...b2b, cap_per_order: value })} /></label>
      </div>
      <label className="row"><input type="checkbox" checked={b2b.quote_earn} onChange={(e) => setB2B({ ...b2b, quote_earn: e.target.checked })} /> امتیاز برای پیش‌فاکتور</label>
      <button className="btn" disabled={busy} onClick={() => save('b2b-points-settings', { enabled: b2b.enabled, toman_per_point: b2b.toman_per_point, cap_per_order: b2b.cap_per_order, quote_earn: b2b.quote_earn })}>ذخیره تنظیمات عمده</button>
    </section>
    <section className="card stack"><h2>سطح‌های خرید عمده</h2>
      <label className="row"><input type="checkbox" checked={settings.wholesale_tiers_enabled} onChange={(e) => setSettings({ ...settings, wholesale_tiers_enabled: e.target.checked })} /> فعال‌سازی سطح و تخفیف خرید عمده</label>
      <label className="label">بازهٔ محاسبهٔ خرید (روز، صفر یعنی خاموش)<NumberInput ariaLabel="بازهٔ محاسبهٔ خرید عمده به روز" min={0} max={3650} value={settings.wholesale_window_days} onChange={(value) => setSettings({ ...settings, wholesale_window_days: value ?? 0 })} /></label>
      <p className="muted">مبنای سطح فقط خرید عمدهٔ تحویل‌شده و خالص از مرجوعی‌ها در بازهٔ بالا است. سطح‌های جدید ابتدا غیرفعال‌اند.</p>
      <button className="btn secondary" disabled={busy} onClick={() => save('settings', settings)}>ذخیره تنظیمات سطح عمده</button>
      <form className="row" style={{ flexWrap: 'wrap' }} onSubmit={addWholesaleTier}>
        <label className="label">نام<input className="input" required value={wholesaleTier.name_fa} onChange={(e) => setWholesaleTier({ ...wholesaleTier, name_fa: e.target.value })} /></label>
        <label className="label">حداقل خرید (تومان)<MoneyInput ariaLabel="حداقل خرید عمده به تومان" min={0} value={wholesaleTier.min_spend_toman} onChange={(value) => setWholesaleTier({ ...wholesaleTier, min_spend_toman: value ?? 0 })} /></label>
        <label className="label">تخفیف درصدی<NumberInput ariaLabel="درصد تخفیف خرید عمده" min={0} max={100} value={wholesaleTier.discount_percent} onChange={(value) => setWholesaleTier({ ...wholesaleTier, discount_percent: value ?? 0 })} /></label>
        <label className="label">سقف تخفیف (تومان)<MoneyInput ariaLabel="سقف تخفیف خرید عمده به تومان" min={0} value={wholesaleTier.discount_cap_toman ? Number(wholesaleTier.discount_cap_toman) : null} onChange={(value) => setWholesaleTier({ ...wholesaleTier, discount_cap_toman: value === null ? '' : String(value) })} /></label>
        <button className="btn" disabled={busy}>افزودن سطح</button>
      </form>
      {wholesaleTiers.map((row) => <div className="row" key={row.id} style={{ flexWrap: 'wrap', justifyContent: 'space-between' }}>
        <span>{row.name_fa} · خرید از {row.min_spend_toman.toLocaleString('fa-IR')} · تخفیف {row.discount_percent}٪{row.discount_cap_toman ? ` تا ${row.discount_cap_toman.toLocaleString('fa-IR')}` : ''}</span>
        <label className="row"><input type="checkbox" checked={row.active} onChange={(e) => void updateWholesaleTier(row, { active: e.target.checked })} />فعال</label>
        <button className="btn sm danger" onClick={() => void updateWholesaleTier(row, { active: false })}>غیرفعال‌سازی</button>
      </div>)}
    </section>
    <section className="card stack"><h2>سطح‌های اشتراک و ماتریس قیمت</h2>
      <form className="row" onSubmit={addPlan} style={{ flexWrap: 'wrap' }}>
        <label className="label">شناسه انگلیسی<input className="input" dir="ltr" pattern="[a-z0-9_-]+" minLength={2} maxLength={48} required value={planForm.code} onChange={(e) => setPlanForm({ ...planForm, code: e.target.value })} /></label>
        <label className="label">عنوان<input className="input" required value={planForm.title_fa} onChange={(e) => setPlanForm({ ...planForm, title_fa: e.target.value })} /></label>
        <label className="label">دوره آزمایشی (روز)<NumberInput ariaLabel="دورهٔ آزمایشی به روز" min={0} value={planForm.trial_days} onChange={(value) => setPlanForm({ ...planForm, trial_days: value ?? 0 })} /></label>
        <button className="btn" disabled={busy}>ساخت سطح</button>
      </form>
      <label className="label">انتخاب سطح<select className="input" value={selectedPlan} onChange={(e) => setSelectedPlan(e.target.value)}>{plans.map((p) => <option key={p.id} value={p.id}>{p.title_fa} ({p.code})</option>)}</select></label>
      {prices.map((p, index) => <div className="row" key={p.duration_months} style={{ flexWrap: 'wrap' }}>
        <strong>{p.duration_months} ماه</strong>
        <label className="label">قیمت پایه (تومان)<MoneyInput ariaLabel={`قیمت پایه ${p.duration_months} ماهه`} min={0} value={p.price_toman} onChange={(value) => setPrices(prices.map((x, i) => i === index ? { ...x, price_toman: value ?? 0 } : x))} /></label>
        <label className="label">نوع تخفیف<select className="input" value={p.discount_type} onChange={(e) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_type: e.target.value, discount_value: e.target.value === 'none' ? 0 : x.discount_value } : x))}><option value="none">بدون تخفیف</option><option value="percent">درصد</option><option value="fixed">مبلغ ثابت</option></select></label>
        <label className="label">مقدار تخفیف{p.discount_type === 'fixed'
          ? <MoneyInput ariaLabel={`تخفیف ثابت ${p.duration_months} ماهه به تومان`} min={0} value={p.discount_value} onChange={(value) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_value: value ?? 0 } : x))} />
          : <NumberInput ariaLabel={`درصد تخفیف ${p.duration_months} ماهه`} min={0} max={100} value={p.discount_value} onChange={(value) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_value: value ?? 0 } : x))} />}</label>
        <label className="label">شروع تخفیف<input className="input" type="datetime-local" value={p.discount_starts_at?.slice(0, 16) || ''} onChange={(e) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_starts_at: e.target.value || null } : x))} /></label>
        <label className="label">پایان تخفیف<input className="input" type="datetime-local" value={p.discount_ends_at?.slice(0, 16) || ''} onChange={(e) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_ends_at: e.target.value || null } : x))} /></label>
        <label className="row"><input type="checkbox" checked={p.active} onChange={(e) => setPrices(prices.map((x, i) => i === index ? { ...x, active: e.target.checked } : x))} />فعال</label>
      </div>)}
      {selectedPlan && prices.length === 3 && <button className="btn" disabled={busy} onClick={savePrices}>ذخیره ماتریس ۱، ۳ و ۱۲ماهه</button>}
    </section>
    <section className="card stack"><h2>مدیریت اشتراک مشتریان</h2>
      <form className="row" onSubmit={searchSubscriptions}><label className="label">جستجو با شناسه مشتری<input className="input" inputMode="numeric" value={subscriptionQuery} onChange={(e) => setSubscriptionQuery(e.target.value)} /></label><button className="btn secondary">جستجو</button></form>
      <form className="row" onSubmit={grantSubscription} style={{ flexWrap: 'wrap' }}>
        <label className="label">شناسه مشتری<NumberInput ariaLabel="شناسهٔ مشتری برای اشتراک دستی" required min={1} value={grant.user_id ? Number(grant.user_id) : null} onChange={(value) => setGrant({ ...grant, user_id: value === null ? '' : String(value) })} /></label>
        <label className="label">سطح اشتراک<select className="input" required value={grant.plan_id} onChange={(e) => setGrant({ ...grant, plan_id: e.target.value })}><option value="">انتخاب کنید</option>{plans.map((p) => <option key={p.id} value={p.id}>{p.title_fa}</option>)}</select></label>
        <label className="label">روز<NumberInput ariaLabel="مدت اشتراک دستی به روز" min={1} max={3650} value={grant.days} onChange={(value) => setGrant({ ...grant, days: value ?? 1 })} /></label>
        <label className="label">دلیل<input className="input" required minLength={3} maxLength={255} value={grant.reason} onChange={(e) => setGrant({ ...grant, reason: e.target.value })} /></label>
        <button className="btn" disabled={busy}>اعطای دستی</button>
      </form>
      <div className="stack">{subscriptions.map((s) => <div key={s.id} className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><span>اشتراک #{s.id} · مشتری {s.user_id} · سطح {s.level_id} · {s.status} · تا {new Date(s.ends_at).toLocaleDateString('fa-IR')}</span>{s.status !== 'revoked' && <button className="btn sm danger" onClick={async () => { const reason = await confirm({ title: 'لغو اشتراک', reason: 'required', reasonLabel: 'دلیل لغو اشتراک', danger: true, confirmLabel: 'لغو اشتراک' }); if (typeof reason !== 'string' || reason.trim().length < 3) return; await api(`${base}/subscriptions/${s.id}/revoke`, { method: 'POST', body: JSON.stringify({ reason, refund: false }) }); setSubscriptions(await api<Subscription[]>(`${base}/subscriptions?limit=100`)); }}>لغو</button>}</div>)}</div>
    </section>
    <section className="card stack"><h2>تعریف مأموریت</h2>
      <form className="stack" onSubmit={addMission}>
        <div className="row" style={{ flexWrap: 'wrap' }}>
          <label className="label">نوع<select className="input" value={mission.type} onChange={(e) => setMission({ ...mission, type: e.target.value })}><option value="first_order">اولین سفارش</option><option value="orders_in_month">تعداد سفارش در ماه</option><option value="verified_review">نظر تأییدشده</option><option value="buy_product">خرید کالا</option><option value="subscription_purchase">خرید اشتراک</option></select></label>
          <label className="label">امتیاز<NumberInput ariaLabel="امتیاز مأموریت" min={0} value={mission.points} onChange={(value) => setMission({ ...mission, points: value ?? 0 })} /></label>
          <label className="label">مهلت دریافت (روز)<NumberInput ariaLabel="مهلت دریافت مأموریت به روز" min={0} value={mission.claim_days} onChange={(value) => setMission({ ...mission, claim_days: value ?? 0 })} /></label>
          <label className="label">سقف سالانه<NumberInput ariaLabel="سقف سالانهٔ مأموریت" min={0} value={mission.yearly_cap ? Number(mission.yearly_cap) : null} onChange={(value) => setMission({ ...mission, yearly_cap: value === null ? '' : String(value) })} /></label>
        </div>
        <label className="label">پارامترها (JSON)<input className="input" dir="ltr" value={mission.params} onChange={(e) => setMission({ ...mission, params: e.target.value })} /></label>
        <button className="btn" type="submit" disabled={busy}>ساخت مأموریت</button>
      </form>
      <div className="stack">{missions.map((m) => <div className="row" key={m.id} style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><span>#{m.id} · {m.type} · {m.points} امتیاز · {m.is_active ? 'فعال' : 'غیرفعال'}</span><button className="btn sm secondary" onClick={async () => { await api(`${base}/missions/${m.id}`, { method: m.is_active ? 'DELETE' : 'PATCH', ...(m.is_active ? {} : { body: JSON.stringify({ is_active: true }) }) }); await refresh(); }}> {m.is_active ? 'غیرفعال‌کردن' : 'فعال‌کردن'} </button></div>)}</div>
    </section>
  </div>;
}
