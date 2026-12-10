'use client';

import Link from 'next/link';
import { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, validateSession } from '@/lib/api';
import { loginRequiredPath } from '@/lib/loginRequired';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

type Price = { plan_price_id: number; duration_months: number; base_price_toman: number; discount_active: boolean; discount_badge_fa: string; final_price_toman: number; per_month_toman: number; discount_ends_at: string | null };
type Plan = { level_id: number; level_code: string; title_fa: string; description_fa: string; featured: boolean; perks: { type: string; params: Record<string, unknown> }[]; prices: Price[] };
type PlansResponse = { enabled: boolean; club_title_fa: string; terms_text_fa: string; plans: Plan[] };
type Gateway = { code: string; name_fa: string };
const perkNames: Record<string, string> = { free_shipping_count: 'ارسال رایگان', free_shipping_threshold: 'ارسال رایگان با حداقل خرید', points_multiplier: 'ضریب امتیاز بیشتر', points_cashback: 'بازگشت امتیاز', monthly_points_grant: 'امتیاز ماهانه', member_prices: 'قیمت ویژهٔ اعضا', member_discount: 'تخفیف اعضا', early_access: 'دسترسی زودتر', exclusive_rewards: 'جایزه‌های ویژه', reward_discount: 'تخفیف جوایز', priority_support: 'پشتیبانی اولویت‌دار', badge: 'نشان عضویت' };

export default function ClubPlansPage() {
  const router = useRouter();
  const toast = useToast();
  const [data, setData] = useState<PlansResponse | null>(null);
  const [duration, setDuration] = useState<number | null>(null);
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [selected, setSelected] = useState<{ plan: Plan; price: Price } | null>(null);
  const [ageAccepted, setAgeAccepted] = useState(false);
  const [gateway, setGateway] = useState('fake');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<PlansResponse>('/club/plans', { auth: false }).then((result) => {
      setData(result);
      const firstDuration = result.plans.flatMap((p) => p.prices.map((x) => x.duration_months)).sort((a, b) => a - b)[0];
      setDuration(firstDuration ?? null);
    }).catch((e) => toast.push(String(e.message || e), 'danger'));
    api<Gateway[]>('/payments/gateways', { auth: false }).then((items) => { setGateways(items); if (items[0]) setGateway(items[0].code); }).catch(() => {});
  }, []); // eslint-disable-line

  const durations = useMemo(() => [...new Set(data?.plans.flatMap((p) => p.prices.map((x) => x.duration_months)) || [])].sort((a, b) => a - b), [data]);
  const [faqOpen, setFaqOpen] = useState(false);

  async function pay() {
    if (!selected || !ageAccepted) return;
    setBusy(true);
    try {
      const session = await validateSession();
      if (!session) { router.push(loginRequiredPath('/club/plans', 'account')); return; }
      const key = `sub-${selected.price.plan_price_id}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      const purchase = await api<{ purchase_id: number; amount_toman: number; starts_at: string }>('/club/subscriptions/checkout', {
        method: 'POST', body: JSON.stringify({ plan_price_id: selected.price.plan_price_id, age_confirmed: true, idempotency_key: key, expected_final_price_toman: selected.price.final_price_toman }),
      });
      const payment = await api<{ redirect_url: string }>('/payments/pay', {
        method: 'POST', body: JSON.stringify({ order_id: 0, purpose: 'club_subscription', subject_id: purchase.purchase_id, gateway_code: gateway, idempotency_key: key }),
      });
      window.location.assign(payment.redirect_url);
    } catch (e: any) {
      if (e?.code === 'plan_price_changed') toast.push('قیمت به‌روز شده است؛ لطفاً انتخاب را دوباره بررسی کنید.', 'danger');
      else toast.push(String(e.message || e), 'danger');
      setBusy(false);
    }
  }

  if (!data) return <main className="container stack" style={{ paddingBlock: 32 }}><h1>اشتراک باشگاه</h1><div className="card skeleton" style={{ height: 240 }} /></main>;
  if (!data.enabled) return <main className="container stack" style={{ paddingBlock: 32 }}><h1>اشتراک باشگاه</h1><div className="card"><p>باشگاه در حال حاضر فعال نیست.</p></div></main>;
  const avgSaving = data.plans.filter((p) => p.prices.some((x) => x.discount_active)).length;
  return <main className="container stack fade-up" style={{ paddingBlock: 32 }}>
    <header className="card stack" style={{ textAlign: 'center' }}><h1 style={{ margin: 0 }}>{data.club_title_fa || 'اشتراک باشگاه'}</h1><p className="muted" style={{ margin: 0 }}>قیمت و مزایای هر سطح را بررسی و مدت اشتراک را انتخاب کنید.</p>{avgSaving > 0 && <span className="badge">قیمت‌ها با تخفیف فعال نمایش داده می‌شوند</span>}</header>
    <div className="row" role="group" aria-label="مدت اشتراک" style={{ justifyContent: 'center', flexWrap: 'wrap' }}>{durations.map((d) => <button key={d} className={`btn ${duration === d ? '' : 'secondary'}`} aria-pressed={duration === d} onClick={() => setDuration(d)}>{d} ماهه</button>)}</div>
    <section className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 270px), 1fr))', gap: 16 }}>
      {data.plans.map((plan) => {
        const price = plan.prices.find((item) => item.duration_months === duration);
        if (!price) return null;
        return <article className="card stack" key={plan.level_id} style={{ border: plan.featured ? '2px solid var(--accent, #8b5e3c)' : undefined }}>
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'start' }}><h2 style={{ margin: 0 }}>{plan.title_fa}</h2>{plan.featured && <span className="badge">پیشنهاد ویژه</span>}</div>
          <p className="muted" style={{ margin: 0 }}>{plan.description_fa}</p>
          {price.discount_active && <span className="badge">{price.discount_badge_fa}</span>}
          <div className="stack" aria-label="قیمت"><strong className="price">{formatToman(price.final_price_toman)} تومان</strong>{price.discount_active && <del className="muted">{formatToman(price.base_price_toman)} تومان</del>}<small className="muted">معادل ماهانه {formatToman(price.per_month_toman)} تومان</small></div>
          <ul>{plan.perks.map((perk, i) => <li key={`${perk.type}-${i}`}>{perkNames[perk.type] || perk.type}{perk.params?.count ? `: ${String(perk.params.count)}` : ''}</li>)}</ul>
          <button className="btn block" onClick={() => { setSelected({ plan, price }); setAgeAccepted(false); }}>انتخاب اشتراک</button>
        </article>;
      })}
    </section>
    <section className="card stack"><button className="btn ghost" aria-expanded={faqOpen} onClick={() => setFaqOpen(!faqOpen)}>سؤالات متداول {faqOpen ? '−' : '+'}</button>{faqOpen && <p>شروع و پایان اشتراک در صفحهٔ تأیید خرید نمایش داده می‌شود. تخفیف فقط در بازهٔ زمانی فعال محاسبه شده و مبلغ پرداختی پیش از انتقال به درگاه دوباره بررسی می‌شود.</p>}<Link href="/account/club">رفتن به باشگاه من ←</Link></section>
    {selected && <div role="presentation" onClick={(e) => { if (e.target === e.currentTarget) setSelected(null); }} style={{ position: 'fixed', inset: 0, zIndex: 100, background: 'rgba(0,0,0,.55)', display: 'grid', alignItems: 'end', justifyItems: 'center' }}>
      <section role="dialog" aria-modal="true" aria-labelledby="checkout-title" className="card stack" style={{ width: 'min(100%, 560px)', maxHeight: '85vh', overflow: 'auto', borderRadius: '20px 20px 0 0' }}>
        <h2 id="checkout-title">تأیید خرید {selected.plan.title_fa}</h2><p>{selected.price.duration_months} ماه · {formatToman(selected.price.final_price_toman)} تومان</p><p className="muted">اشتراک پس از پرداخت فعال می‌شود. در صورت داشتن اشتراک فعال، تاریخ شروع بعد از پایان آن خواهد بود.</p>
        {gateways.length > 1 && <label className="label">درگاه پرداخت<select className="input" value={gateway} onChange={(e) => setGateway(e.target.value)}>{gateways.map((g) => <option key={g.code} value={g.code}>{g.name_fa}</option>)}</select></label>}
        {data.terms_text_fa && <details><summary>شرایط اشتراک</summary><p style={{ whiteSpace: 'pre-wrap' }}>{data.terms_text_fa}</p></details>}
        <label className="row"><input type="checkbox" checked={ageAccepted} onChange={(e) => setAgeAccepted(e.target.checked)} /> بالای ۱۸ سال هستم و شرایط اشتراک را می‌پذیرم.</label>
        <div className="row" style={{ justifyContent: 'end', flexWrap: 'wrap' }}><button className="btn secondary" onClick={() => setSelected(null)}>بازگشت</button><button className="btn" disabled={!ageAccepted || busy} onClick={pay}>{busy ? 'در حال انتقال…' : 'ادامه به پرداخت'}</button></div>
      </section>
    </div>}
  </main>;
}
