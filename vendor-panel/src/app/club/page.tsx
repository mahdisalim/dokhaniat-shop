'use client';

import { useEffect, useState } from 'react';
import { api, toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import { NumberInput } from '@/components/ui/NumericInput';

type Price = { id: number; duration_months: number; base_price_toman: number; final_price_toman: number; discount_type: string; discount_value: number };
type Plan = { id: number; code: string; title_fa: string; description_fa: string; prices: Price[]; perks: { type: string; params: Record<string, unknown> }[] };
type Summary = { subscription: { title_fa: string; ends_at: string; perks: { type: string; params: Record<string, unknown> }[] } | null };
type Member = { enabled: boolean; member_prices_enabled: boolean; member_free_shipping: boolean; wholesale_extra_pct: number; terms_version: string; joined_at: string | null; left_at: string | null };
type Gateway = { code: string; name_fa: string };

export default function VendorClubPage() {
  const { loading: vendorLoading, profile, error: vendorError } = useVendor({ needApproved: true });
  const [plans, setPlans] = useState<Plan[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [member, setMember] = useState<Member>({ enabled: false, member_prices_enabled: false, member_free_shipping: false, wholesale_extra_pct: 0, terms_version: '', joined_at: null, left_at: null });
  const [accepted, setAccepted] = useState(false);
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [gateway, setGateway] = useState('fake');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  async function load() {
    const [p, s, status, currentMember] = await Promise.all([
      vapi<Plan[]>('/club/plans'), vapi<Summary>('/club'), vapi<{ enabled: boolean }>('/club/status'), vapi<Member>('/club/member-program'),
    ]);
    setPlans(p); setSummary(s); setMember(currentMember);
    setAccepted(Boolean(currentMember.joined_at && !currentMember.left_at && currentMember.terms_version));
    if (!status.enabled) setMessage('برنامهٔ باشگاه فروشندگان در حال حاضر غیرفعال است.');
  }
  useEffect(() => { void load().catch((e) => setMessage(e.message || 'خطا در دریافت اطلاعات')); }, []);
  useEffect(() => { api<Gateway[]>('/payments/gateways', { auth: false }).then((rows) => { setGateways(rows); if (rows[0]) setGateway(rows[0].code); }).catch(() => {}); }, []);

  async function saveProgram() {
    setBusy(true); setMessage('');
    try {
      const saved = await vapi<Member>('/club/member-program', { method: 'PUT', body: JSON.stringify({ ...member, accept_terms: accepted }) });
      setMember(saved); setMessage(accepted ? 'عضویت در برنامهٔ قیمت اعضا ثبت شد.' : 'عضویت در برنامه متوقف شد.');
    } catch (e: any) { setMessage(e.message || 'ذخیره انجام نشد'); }
    finally { setBusy(false); }
  }

  async function buy(plan: Plan, price: Price) {
    setBusy(true); setMessage('');
    try {
      const key = `vendor-plan-${price.id}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
      const purchase = await vapi<{ purchase_id: number }>('/club/plans/checkout', { method: 'POST', body: JSON.stringify({ vendor_plan_price_id: price.id, idempotency_key: key, expected_final_price_toman: price.final_price_toman }) });
      const payment = await api<{ redirect_url: string }>('/payments/pay', { method: 'POST', body: JSON.stringify({ order_id: 0, purpose: 'vendor_plan', subject_id: purchase.purchase_id, gateway_code: gateway, idempotency_key: key }) });
      window.location.assign(payment.redirect_url);
    } catch (e: any) { setMessage(e.message || `خرید ${plan.title_fa} انجام نشد`); setBusy(false); }
  }

  if (vendorLoading || !profile) return <main className="container stack" role="status">{vendorError || 'در حال بررسی دسترسی…'}</main>;
  return <main className="container stack" style={{ paddingBlock: 28 }}>
    <h1>باشگاه فروشندگان</h1>
    {message && <p role="status" className="card">{message}</p>}
    {!member.enabled ? <p className="card muted">برنامهٔ باشگاه فروشندگان در حال حاضر غیرفعال است.</p> : <>
    <section className="card stack"><h2>وضعیت پلن من</h2>
      {summary?.subscription ? <p>{summary.subscription.title_fa} · فعال تا {new Date(summary.subscription.ends_at).toLocaleDateString('fa-IR')}</p> : <p className="muted">پلن پولی فعالی ندارید.</p>}
      {summary?.subscription?.perks.map((p, i) => <p key={`${p.type}-${i}`}>{p.type}: {JSON.stringify(p.params)}</p>)}
    </section>
    <section className="card stack"><h2>عضویت در قیمت اعضا</h2>
      <label className="row"><input type="checkbox" checked={member.member_prices_enabled} onChange={(e) => setMember({ ...member, member_prices_enabled: e.target.checked })} /> قیمت اعضا را برای کالاها فعال می‌کنم</label>
      <label className="row"><input type="checkbox" checked={member.member_free_shipping} onChange={(e) => setMember({ ...member, member_free_shipping: e.target.checked })} /> ارسال رایگان اعضا را می‌پذیرم</label>
      <label className="label">تخفیف اضافه برای خریدار عمده (درصد)<NumberInput ariaLabel="درصد تخفیف اضافه برای خریدار عمده" min={0} max={100} value={member.wholesale_extra_pct} onChange={(value) => setMember({ ...member, wholesale_extra_pct: value ?? 0 })} /></label>
      <label className="row"><input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} /> قوانین مشارکت را می‌پذیرم؛ تخفیف را فروشنده تأمین می‌کند و کارمزد بر مبنای قیمت اعضا محاسبه می‌شود.</label>
      <button className="btn" disabled={busy || (accepted && !member.member_prices_enabled && !member.member_free_shipping && member.wholesale_extra_pct === 0)} onClick={() => void saveProgram()}>{accepted ? 'ذخیره و پیوستن' : 'توقف عضویت'}</button>
    </section>
    <section className="stack"><h2>پلن‌های فروشنده</h2>
      <label className="label">درگاه پرداخت<select className="input" value={gateway} onChange={(e) => setGateway(e.target.value)}>{gateways.map((g) => <option key={g.code} value={g.code}>{g.name_fa}</option>)}</select></label>
      {plans.length === 0 && <p className="muted">فعلاً پلنی برای خرید تعریف نشده است.</p>}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 260px), 1fr))', gap: 16 }}>
        {plans.map((p) => <article className="card stack" key={p.id}><h3>{p.title_fa}</h3><p>{p.description_fa}</p>
          {p.prices.map((price) => <div className="row" key={price.id} style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <span>{price.duration_months} ماه · {price.discount_type !== 'none' && <del>{toman(price.base_price_toman)} </del>}{toman(price.final_price_toman)}
              {price.final_price_toman < price.base_price_toman && <span className="badge" style={{ marginInlineStart: 8 }}>
                {Math.floor((price.base_price_toman - price.final_price_toman) * 100 / price.base_price_toman)}٪ تخفیف
              </span>}
              <small className="muted" style={{ display: 'block' }}>ماهانه {toman(Math.floor(price.final_price_toman / price.duration_months))}</small>
            </span>
            <button className="btn sm" disabled={busy} onClick={() => void buy(p, price)}>خرید پلن</button>
          </div>)}
        </article>)}
      </div>
    </section>
    </>}
  </main>;
}
