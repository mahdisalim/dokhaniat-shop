'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useRequireAdmin } from '@/hooks/useRequireAdmin';
import { useToast } from '@/context/ToastContext';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';

type Price = { id: number | null; duration_months: number; price_toman: number; discount_type: string; discount_value: number; active: boolean };
type Perk = { type: string; params: Record<string, unknown>; sort_order: number };
type Plan = { id: number; code: string; title_fa: string; description_fa: string; is_active: boolean; prices: Price[]; perks: Perk[] };
const base = '/club/admin/club';
const blankPrices = () => [1, 3, 12].map((duration_months) => ({ id: null, duration_months, price_toman: 0, discount_type: 'none', discount_value: 0, active: false }));

export default function VendorProgramAdmin() {
  const { ready } = useRequireAdmin();
  const toast = useToast();
  const [enabled, setEnabled] = useState(false);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [prices, setPrices] = useState<Price[]>(blankPrices());
  const [perksText, setPerksText] = useState('[{"type":"badge","params":{"label_fa":"فروشندهٔ ویژه"}}]');
  const [form, setForm] = useState({ code: '', title_fa: '', description_fa: '' });
  const [busy, setBusy] = useState(false);
  async function load() {
    const [settings, rows] = await Promise.all([api<{ vendor_program_enabled: boolean }>(`${base}/settings`), api<Plan[]>(`${base}/vendor-plan-levels`)]);
    setEnabled(settings.vendor_program_enabled); setPlans(rows);
    if (selected) {
      const current = rows.find((p) => p.id === selected);
      setPrices(current?.prices?.length ? current.prices : blankPrices());
      setPerksText(JSON.stringify(current?.perks || [], null, 2));
    }
  }
  useEffect(() => { if (ready) void load().catch((e) => toast.push(String(e.message || e), 'danger')); }, [ready]); // eslint-disable-line
  useEffect(() => { if (!selected) return; const row = plans.find((p) => p.id === selected); setPrices(row?.prices?.length ? row.prices : blankPrices()); setPerksText(JSON.stringify(row?.perks || [], null, 2)); }, [selected]);
  async function create(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try { const row = await api<{ id: number }>(`${base}/vendor-plan-levels`, { method: 'POST', body: JSON.stringify({ ...form, is_active: false }) }); setForm({ code: '', title_fa: '', description_fa: '' }); await load(); setSelected(row.id); }
    catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }
  async function saveAll() {
    if (!selected) return; setBusy(true);
    try {
      await api(`${base}/vendor-plan-levels/${selected}/prices`, { method: 'PUT', body: JSON.stringify(prices) });
      await api(`${base}/vendor-plan-levels/${selected}/perks`, { method: 'PUT', body: perksText });
      toast.push('قیمت‌ها و مزایا ذخیره شد', 'ok'); await load();
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); } finally { setBusy(false); }
  }
  if (!ready) return <p className="muted">در حال بررسی دسترسی…</p>;
  return <main className="stack fade-up"><h1>برنامهٔ فروشندگان</h1>
    <section className="card stack"><h2>وضعیت برنامه</h2><label className="row"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> فعال‌سازی پلن فروشنده و عضویت قیمت اعضا</label>
      <button className="btn" disabled={busy} onClick={async () => { await api(`${base}/settings`, { method: 'PUT', body: JSON.stringify({ vendor_program_enabled: enabled }) }); toast.push('وضعیت برنامه ذخیره شد', 'ok'); }}>ذخیره وضعیت</button>
    </section>
    <section className="card stack"><h2>تعریف پلن</h2><form className="row" style={{ flexWrap: 'wrap' }} onSubmit={create}>
      <label className="label">کد انگلیسی<input className="input" required minLength={2} maxLength={48} pattern="[A-Za-z0-9_-]+" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} /></label>
      <label className="label">عنوان<input className="input" required value={form.title_fa} onChange={(e) => setForm({ ...form, title_fa: e.target.value })} /></label>
      <label className="label">توضیح<input className="input" value={form.description_fa} onChange={(e) => setForm({ ...form, description_fa: e.target.value })} /></label>
      <button className="btn" disabled={busy}>ساخت پلن غیرفعال</button>
    </form>
    {plans.map((p) => <div key={p.id} className="row" style={{ justifyContent: 'space-between' }}><button className="btn secondary" onClick={() => setSelected(p.id)}>{p.title_fa} ({p.code})</button>
      <label className="row"><input type="checkbox" checked={p.is_active} onChange={async (e) => { await api(`${base}/vendor-plan-levels/${p.id}`, { method: 'PATCH', body: JSON.stringify({ is_active: e.target.checked }) }); await load(); }} /> فعال</label></div>)}
    </section>
    {selected && <section className="card stack"><h2>قیمت و مزایا</h2>{prices.map((p, index) => <div className="row" key={p.duration_months} style={{ flexWrap: 'wrap' }}>
      <strong>{p.duration_months} ماه</strong><label className="label">قیمت پایه<MoneyInput ariaLabel={`قیمت پایه ${p.duration_months} ماهه`} min={0} value={p.price_toman} onChange={(value) => setPrices(prices.map((x, i) => i === index ? { ...x, price_toman: value ?? 0 } : x))} /></label>
      <label className="label">نوع تخفیف<select className="input" value={p.discount_type} onChange={(e) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_type: e.target.value } : x))}><option value="none">بدون تخفیف</option><option value="percent">درصد</option><option value="fixed">مبلغ ثابت</option></select></label>
      <label className="label">مقدار تخفیف{p.discount_type === 'fixed'
        ? <MoneyInput ariaLabel={`تخفیف ثابت ${p.duration_months} ماهه به تومان`} min={0} value={p.discount_value} onChange={(value) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_value: value ?? 0 } : x))} />
        : <NumberInput ariaLabel={`درصد تخفیف ${p.duration_months} ماهه`} min={0} value={p.discount_value} onChange={(value) => setPrices(prices.map((x, i) => i === index ? { ...x, discount_value: value ?? 0 } : x))} />}</label>
      <label className="row"><input type="checkbox" checked={p.active} onChange={(e) => setPrices(prices.map((x, i) => i === index ? { ...x, active: e.target.checked } : x))} />قابل خرید</label>
    </div>)}
      <label className="label">مزایا به شکل JSON<textarea className="input" rows={6} dir="ltr" value={perksText} onChange={(e) => setPerksText(e.target.value)} /></label>
      <p className="muted">نوع‌های مجاز: commission_rebate_pct، featured_slots، badge، support_priority، campaign_early_access</p>
      <button className="btn" disabled={busy} onClick={() => void saveAll()}>ذخیره قیمت و مزایا</button>
    </section>}
  </main>;
}
