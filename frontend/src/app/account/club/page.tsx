'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { formatJalali, formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

type ClubData = { enabled: boolean; balance: number; pending_points: number; expiring_points_30d: number; tier: { id: number; name_fa: string; min_spend_toman: number; earn_multiplier_percent: number } | null; recent_ledger: { id: number; kind: string; channel: string; points: number; note: string; created_at: string | null }[] };
type Subscription = { active: boolean; subscription: { id: number; title_fa: string; level_code: string; starts_at: string; ends_at: string; duration_months: number; perks: { type: string; params: Record<string, unknown> }[] } | null };
type Mission = { id: number; type: string; params: Record<string, unknown>; points: number; target_count: number; count: number; period_key: string; completed_at: string | null; claimable_until: string | null; claimed_at: string | null; can_claim: boolean };
const missionNames: Record<string, string> = { first_order: 'اولین سفارش', orders_in_month: 'سفارش‌های این ماه', verified_review: 'ثبت نظر تأییدشده', buy_product: 'خرید کالای منتخب', subscription_purchase: 'خرید یا تمدید اشتراک' };
type Reward = { id: number; title_fa: string; points_cost: number; discount_kind: string; discount_value: number; max_cap_toman: number | null; min_order_toman: number | null; channel_scope: string };
type RewardsResponse = { enabled: boolean; rewards: Reward[] };
type RedeemResponse = { id: number; status: string; points_spent: number; code: string | null; channel_scope: string | null };
const kindNames: Record<string, string> = { earn: 'امتیاز خرید', earn_pending: 'امتیاز در انتظار', spend: 'خرج امتیاز', expire: 'انقضای امتیاز', adjust: 'اصلاح امتیاز', reverse: 'برگشت امتیاز', cashback: 'بازگشت امتیاز' };

export default function AccountClubPage() {
  const toast = useToast();
  const [club, setClub] = useState<ClubData | null>(null);
  const [subscription, setSubscription] = useState<Subscription | null>(null);
  const [missions, setMissions] = useState<Mission[]>([]);
  const [claiming, setClaiming] = useState<number | null>(null);
  const [tab, setTab] = useState<'overview' | 'missions' | 'history' | 'rewards'>('overview');
  const [rewardChannel, setRewardChannel] = useState<'retail' | 'wholesale'>('retail');
  const [rewards, setRewards] = useState<Reward[] | null>(null);
  const [rewardsError, setRewardsError] = useState('');
  const [redeeming, setRedeeming] = useState<number | null>(null);
  const [redeemed, setRedeemed] = useState<{ title_fa: string; code: string; points_spent: number } | null>(null);
  const redeemKeys = useRef(new Map<number, string>());
  const [error, setError] = useState('');
  useEffect(() => {
    let cancelled = false;
    Promise.all([api<ClubData>('/club/me'), api<Subscription>('/club/subscriptions/me'), api<Mission[]>('/club/missions')]).then(([c, s, m]) => {
      if (!cancelled) { setClub(c); setSubscription(s); setMissions(m); }
    }).catch((e) => { if (!cancelled) setError(String(e.message || e)); });
    const params = new URLSearchParams(window.location.search);
    if (params.has('paid')) toast.push('پرداخت ثبت شد؛ وضعیت اشتراک را همین‌جا بررسی کنید.', 'ok');
    if (params.has('pending')) toast.push('پرداخت انجام شده و فعال‌سازی اشتراک در حال پیگیری است.', 'danger');
    if (params.has('failed')) toast.push('پرداخت اشتراک تکمیل نشد.', 'danger');
    if (params.has('refund')) toast.push('پرداخت نیازمند بررسی و بازپرداخت است.', 'danger');
    const requestedTab = params.get('tab') === 'rewards' ? 'rewards' : 'overview';
    const requestedChannel = params.get('channel') === 'wholesale' ? 'wholesale' : 'retail';
    if (requestedTab === 'rewards') {
      setTab('rewards');
      setRewardChannel(requestedChannel);
      window.history.replaceState(null, '', requestedChannel === 'wholesale'
        ? '/account/club?tab=rewards&channel=wholesale' : '/account/club?tab=rewards');
    } else if (params.toString()) window.history.replaceState(null, '', '/account/club');
    return () => { cancelled = true; };
  }, []); // eslint-disable-line

  async function claimMission(id: number) {
    setClaiming(id);
    try {
      const result = await api<{ points: number }>(`/club/missions/${id}/claim`, { method: 'POST' });
      const [c, m] = await Promise.all([api<ClubData>('/club/me'), api<Mission[]>('/club/missions')]);
      setClub(c); setMissions(m); toast.push(`${result.points.toLocaleString('fa-IR')} امتیاز دریافت شد.`, 'ok');
    } catch (e: any) { toast.push(String(e.message || e), 'danger'); }
    finally { setClaiming(null); }
  }

  useEffect(() => {
    if (tab !== 'rewards' || !club?.enabled) return;
    let cancelled = false;
    setRewards(null);
    setRewardsError('');
    api<RewardsResponse>(`/club/rewards?channel=${rewardChannel}`).then((result) => {
      if (!cancelled) setRewards(result.enabled ? result.rewards : []);
    }).catch((e) => { if (!cancelled) setRewardsError(String(e.message || e)); });
    return () => { cancelled = true; };
  }, [tab, rewardChannel, club?.enabled]);

  function chooseTab(next: 'overview' | 'missions' | 'history' | 'rewards') {
    setTab(next);
    if (next === 'rewards') {
      window.history.replaceState(null, '', rewardChannel === 'wholesale'
        ? '/account/club?tab=rewards&channel=wholesale' : '/account/club?tab=rewards');
    } else window.history.replaceState(null, '', '/account/club');
  }

  async function redeemReward(reward: Reward) {
    const key = redeemKeys.current.get(reward.id) || crypto.randomUUID();
    redeemKeys.current.set(reward.id, key);
    setRedeeming(reward.id);
    try {
      const result = await api<RedeemResponse>(`/club/rewards/${reward.id}/redeem`, {
        method: 'POST', body: JSON.stringify({ idempotency_key: key, channel: rewardChannel }),
      });
      redeemKeys.current.delete(reward.id);
      if (result.code) setRedeemed({ title_fa: reward.title_fa, code: result.code, points_spent: result.points_spent });
      toast.push('جایزه با امتیاز شما ثبت شد.', 'ok');
      api<ClubData>('/club/me').then(setClub).catch(() => {});
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
    } finally {
      setRedeeming(null);
    }
  }

  if (!club || !subscription) return <div className="stack"><h1>باشگاه من</h1>{error ? <section className="card" role="alert"><p>{error}</p><button className="btn secondary" onClick={() => window.location.reload()}>تلاش دوباره</button></section> : <div className="card skeleton" style={{ height: 220 }} />}</div>;
  if (!club.enabled) return <div className="stack"><h1>باشگاه من</h1><section className="card stack"><p>باشگاه در حال حاضر فعال نیست.</p></section></div>;
  return <div className="stack fade-up">
    <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><h1 style={{ margin: 0 }}>باشگاه من</h1><Link className="btn secondary" href="/club/plans">مشاهدهٔ اشتراک‌ها</Link></div>
    <section className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 190px), 1fr))', gap: 12 }}>
      <article className="card stack"><span className="muted">امتیاز قابل استفاده</span><strong style={{ fontSize: '2rem' }}>{club.balance.toLocaleString('fa-IR')}</strong></article>
      <article className="card stack"><span className="muted">امتیاز در انتظار</span><strong style={{ fontSize: '2rem' }}>{club.pending_points.toLocaleString('fa-IR')}</strong></article>
      <article className="card stack"><span className="muted">انقضا در ۳۰ روز آینده</span><strong style={{ fontSize: '2rem' }}>{club.expiring_points_30d.toLocaleString('fa-IR')}</strong></article>
    </section>
    <section className="card stack"><div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><div><h2 style={{ margin: 0 }}>سطح عضویت</h2><p>{club.tier?.name_fa || 'عضو باشگاه'}{club.tier ? ` · ضریب امتیاز ${club.tier.earn_multiplier_percent}٪` : ''}</p></div><div className="row"><span className={`badge ${subscription.active ? 'success' : ''}`}>{subscription.active ? 'اشتراک فعال' : 'بدون اشتراک فعال'}</span><Link className="btn sm" href="/club/plans">{subscription.active ? 'تمدید یا ارتقا' : 'انتخاب اشتراک'}</Link></div></div>
      {subscription.subscription && <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><strong>{subscription.subscription.title_fa}</strong><span>تا {formatJalali(subscription.subscription.ends_at)}</span></div>}
    </section>
    <nav className="row" role="tablist" aria-label="بخش‌های باشگاه" style={{ flexWrap: 'wrap' }}>
      <button role="tab" aria-selected={tab === 'overview'} className={`btn ${tab === 'overview' ? '' : 'secondary'}`} onClick={() => chooseTab('overview')}>نمای کلی</button>
      <button role="tab" aria-selected={tab === 'missions'} className={`btn ${tab === 'missions' ? '' : 'secondary'}`} onClick={() => chooseTab('missions')}>مأموریت‌ها</button>
      <button role="tab" aria-selected={tab === 'history'} className={`btn ${tab === 'history' ? '' : 'secondary'}`} onClick={() => chooseTab('history')}>تاریخچه</button>
      <button role="tab" aria-selected={tab === 'rewards'} className={`btn ${tab === 'rewards' ? '' : 'secondary'}`} onClick={() => chooseTab('rewards')}>خرج امتیاز</button>
    </nav>
    {tab === 'overview' && <section className="card stack"><h2>مزایای اشتراک</h2>{subscription.subscription ? <ul>{subscription.subscription.perks.map((perk, i) => <li key={`${perk.type}-${i}`}>{perk.type}{perk.params?.count ? `: ${String(perk.params.count)}` : ''}</li>)}</ul> : <p className="muted">با انتخاب اشتراک، مزایای ویژه برای شما فعال می‌شود.</p>}</section>}
    {tab === 'missions' && <section className="card stack"><h2>مأموریت‌های من</h2>{missions.length ? missions.map((mission) => <article className="card stack" key={mission.id}>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><strong>{missionNames[mission.type] || mission.type}</strong><span className="badge">{mission.points.toLocaleString('fa-IR')} امتیاز</span></div>
      <p className="muted" style={{ margin: 0 }}>{mission.type === 'buy_product' && mission.params.product_id ? `شناسهٔ کالا: ${String(mission.params.product_id)}` : mission.period_key ? `بازه: ${mission.period_key}` : 'پیشرفت با تکمیل سفارش‌های واجد شرایط ثبت می‌شود.'}</p>
      <div role="progressbar" aria-label={`پیشرفت ${missionNames[mission.type] || mission.type}`} aria-valuemin={0} aria-valuemax={mission.target_count} aria-valuenow={Math.min(mission.count, mission.target_count)}>{Math.min(mission.count, mission.target_count).toLocaleString('fa-IR')} از {mission.target_count.toLocaleString('fa-IR')}</div>
      {mission.can_claim ? <button className="btn" disabled={claiming !== null} onClick={() => void claimMission(mission.id)}>{claiming === mission.id ? 'در حال دریافت…' : 'دریافت امتیاز'}</button> : mission.claimed_at ? <span className="badge success">دریافت شده</span> : mission.completed_at ? <span className="muted">مهلت دریافت تمام شده است.</span> : null}
      {mission.can_claim && mission.claimable_until && <small className="muted">مهلت دریافت تا {formatJalali(mission.claimable_until)}</small>}
    </article>) : <p className="muted">در حال حاضر مأموریت فعالی ندارید.</p>}</section>}
    {tab === 'history' && <section className="card stack"><h2>تاریخچه امتیاز</h2>{club.recent_ledger.length ? club.recent_ledger.map((row) => <div key={row.id} className="row" style={{ justifyContent: 'space-between', borderBottom: '1px solid var(--border, #ddd)', paddingBlock: 8, flexWrap: 'wrap' }}><span>{kindNames[row.kind] || row.note || row.kind} · {row.channel === 'wholesale' ? 'عمده' : 'خرده'}</span><strong dir="ltr" style={{ color: row.points > 0 ? 'var(--success, #247a43)' : undefined }}>{row.points > 0 ? '+' : ''}{row.points.toLocaleString('fa-IR')}</strong><time className="muted">{row.created_at ? formatJalali(row.created_at) : '—'}</time></div>) : <p className="muted">تراکنشی ثبت نشده است.</p>}</section>}
    {tab === 'rewards' && <section className="card stack">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <h2 style={{ margin: 0 }}>جایزه‌های قابل دریافت</h2>
        <label className="row" style={{ gap: 8 }}>برای خرید
          <select value={rewardChannel} onChange={(event) => {
            const next = event.target.value === 'wholesale' ? 'wholesale' : 'retail';
            setRewardChannel(next);
            window.history.replaceState(null, '', next === 'wholesale'
              ? '/account/club?tab=rewards&channel=wholesale' : '/account/club?tab=rewards');
          }}>
            <option value="retail">خرده</option><option value="wholesale">عمده</option>
          </select>
        </label>
      </div>
      {redeemed && <div className="card stack" role="status">
        <strong>کد جایزهٔ «{redeemed.title_fa}» صادر شد</strong>
        <code dir="ltr" style={{ fontSize: '1.2rem', userSelect: 'all' }}>{redeemed.code}</code>
        <span className="muted">{redeemed.points_spent.toLocaleString('fa-IR')} امتیاز از کیف شما کم شد.</span>
      </div>}
      {rewardsError ? <p role="alert" style={{ color: 'var(--color-danger)' }}>{rewardsError}</p>
        : rewards === null ? <div className="card skeleton" style={{ height: 100 }} aria-busy="true" />
          : rewards.length === 0 ? <p className="muted">در این کانال جایزهٔ فعالی برای دریافت وجود ندارد.</p>
            : <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 12 }}>
              {rewards.map((reward) => <article key={reward.id} className="card stack">
                <strong>{reward.title_fa}</strong>
                <span>{reward.discount_kind === 'percent'
                  ? `${reward.discount_value.toLocaleString('fa-IR')}٪ تخفیف`
                  : `${formatToman(reward.discount_value)} تومان تخفیف`}</span>
                {reward.min_order_toman != null && reward.min_order_toman > 0 ? <span className="muted">حداقل خرید: {formatToman(reward.min_order_toman)} تومان</span> : null}
                {reward.max_cap_toman != null && reward.max_cap_toman > 0 ? <span className="muted">سقف تخفیف: {formatToman(reward.max_cap_toman)} تومان</span> : null}
                <button className="btn" disabled={redeeming !== null || club.balance < reward.points_cost}
                  onClick={() => redeemReward(reward)}>
                  {redeeming === reward.id ? 'در حال ثبت…' : `دریافت با ${reward.points_cost.toLocaleString('fa-IR')} امتیاز`}
                </button>
                {club.balance < reward.points_cost ? <span className="muted">امتیاز شما برای این جایزه کافی نیست.</span> : null}
              </article>)}
            </div>}
    </section>}
    {club.tier && <p className="muted">حداقل خرید لازم برای سطح فعلی: {formatToman(club.tier.min_spend_toman)} تومان</p>}
  </div>;
}
