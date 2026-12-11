'use client';
import Link from 'next/link';
import { FormEvent, useEffect, useState } from 'react';
import { api, faNum, toman, vapi } from '@/lib/api';
import { useVendor } from '@/components/useVendor';
import Msg from '@/components/Msg';
import { Empty, Loading } from '@/components/States';
import PlatformOffersPanel from './PlatformOffersPanel';

type Entry = { channel?: 'retail' | 'wholesale' | null; id: number; txn_id?: number; order_id: number; vendor_order_id: number | null; kind: string; kind_fa: string; amount_toman: number; bucket?: string;
  status: string; payable_at: string | null; payout_id: number | null; note_fa: string; created_at: string | null };
type Payout = { id: number; amount_toman: number; status: string; bank_reference: string; paid_at: string | null; created_at: string | null;
  breakdown: Record<string, number> };
type Gateway = { code: string; name_fa: string };
type Fin = {
  wallet_mode?: boolean; withdrawals_enabled?: boolean;
  balances: { pending: number; payable: number; in_payout: number; paid: number; deposit?: number; gift?: number; debt_toman?: number };
  totals: { sales: number; commission: number; service_fees: number; shipping: number; refunds: number; adjustments: number };
  withdrawal_rules?: { min_toman: number | null; max_per_day_toman: number | null; max_requests_per_day: number | null };
  entries: Entry[]; payouts: Payout[];
  gift_campaigns?: { id: number; name_fa: string; trigger: string; starts_on: string; ends_on: string;
    gift_valid_days: number | null; min_topup_toman: number | null; bonus_bp: number | null; fixed_amount: number | null }[];
  rules: { payable_after_days: number; min_payout_toman: number; note_fa: string };
  payout_account: { iban_masked: string; holder_name: string; bank_name: string };
};
const STATUS_FA: Record<string, string> = { pending: 'در انتظار پایان مهلت', payable: 'قابل تسویه', in_payout: 'در دستهٔ تسویه', paid: 'پرداخت‌شده', posted: 'ثبت‌شده' };
const PAYOUT_FA: Record<string, string> = { requested: 'درخواست ثبت شد', approved: 'تأیید شد', batched: 'در دستهٔ واریز', pending: 'در انتظار واریز', paid: 'واریز شد', failed: 'ناموفق', rejected: 'رد شد', cancelled: 'لغو شد', expired: 'منقضی شد' };
const dt = (s?: string | null) => (s ? new Date(s).toLocaleDateString('fa-IR') : '—');
const signed = (n: number) => (n < 0 ? `− ${toman(-n)}` : toman(n));
const jalaliDate = (value: string) => new Date(`${value}T12:00:00Z`).toLocaleDateString('fa-IR-u-ca-persian', { timeZone: 'UTC' });

export default function FinancePage() {
  const { profile } = useVendor({ needApproved: true });
  const [fin, setFin] = useState<Fin | null>(null);
  const [err, setErr] = useState('');
  const [channel, setChannel] = useState('');
  const [reload, setReload] = useState(0);
  const [withdrawalAmount, setWithdrawalAmount] = useState('');
  const [withdrawalBusy, setWithdrawalBusy] = useState(false);
  const [withdrawalMessage, setWithdrawalMessage] = useState('');
  const [depositAmount, setDepositAmount] = useState('');
  const [depositBusy, setDepositBusy] = useState(false);
  const [depositMessage, setDepositMessage] = useState('');
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [gateway, setGateway] = useState('fake');
  useEffect(() => {
    if (profile?.status !== 'approved') return;
    let current = true;
    setErr('');
    vapi<Fin>(`/finance${channel ? '?channel=' + channel : ''}`)
      .then((result) => { if (current) setFin(result); })
      .catch((e: Error) => { if (current) setErr(e.message); });
    return () => { current = false; };
  }, [profile, channel, reload]);
  useEffect(() => {
    if (!fin?.wallet_mode) return;
    let current = true;
    api<Gateway[]>('/payments/gateways', { auth: false })
      .then((rows) => { if (current) { setGateways(rows); if (rows[0]) setGateway(rows[0].code); } })
      .catch(() => {});
    return () => { current = false; };
  }, [fin?.wallet_mode]);
  if (!profile || (!fin && !err)) return <Loading />;
  if (!fin) return <div className="stack"><h1 style={{ margin: 0 }}>مالی</h1><Msg kind="err" text={err} /></div>;
  const b = fin.balances, t = fin.totals;
  async function submitWithdrawal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const amount = Number(withdrawalAmount);
    if (!Number.isSafeInteger(amount) || amount <= 0) {
      setWithdrawalMessage('مبلغ را به تومان و به‌صورت عدد صحیح وارد کنید.');
      return;
    }
    setWithdrawalBusy(true);
    setWithdrawalMessage('');
    try {
      await vapi('/finance/withdrawals', { method: 'POST', body: JSON.stringify({
        amount_toman: amount,
        idempotency_key: `vendor-withdraw:${crypto.randomUUID()}`,
      }) });
      setWithdrawalAmount('');
      setWithdrawalMessage('درخواست برداشت ثبت شد و برای بررسی ارسال شد.');
      setReload((value) => value + 1);
    } catch (error) {
      setWithdrawalMessage(error instanceof Error ? error.message : 'ثبت درخواست برداشت انجام نشد.');
    } finally { setWithdrawalBusy(false); }
  }
  async function submitDeposit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const amount = Number(depositAmount);
    const vendorId = profile?.catalog_vendor_id;
    if (!Number.isSafeInteger(amount) || amount <= 0 || !vendorId) {
      setDepositMessage('مبلغ و حساب فروشگاه را بررسی کنید.');
      return;
    }
    setDepositBusy(true);
    setDepositMessage('');
    try {
      const payment = await api<{ redirect_url: string }>('/payments/pay', { method: 'POST', body: JSON.stringify({
        order_id: 0,
        purpose: 'vendor_deposit',
        subject_id: vendorId,
        amount_toman: amount,
        gateway_code: gateway,
        idempotency_key: `vendor-deposit-${vendorId}-${crypto.randomUUID()}`,
      }) });
      window.location.assign(payment.redirect_url);
    } catch (error) {
      setDepositMessage(error instanceof Error ? error.message : 'شروع واریز انجام نشد.');
      setDepositBusy(false);
    }
  }
  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>مالی</h1>
      {profile.wholesale_enabled && <label className="row">کانال فروش
        <select className="input" value={channel} onChange={(event) => setChannel(event.target.value)}>
          <option value="">همه</option><option value="retail">خرده</option><option value="wholesale">عمده</option>
        </select>
      </label>}
      <Msg kind="err" text={err} />
      <p className="muted" style={{ margin: 0 }}>موجودی و وضعیت تسویهٔ فروشگاه را ببینید.</p>
      <details className="muted"><summary>بیشتر بدانید</summary><p>{fin.rules.note_fa}</p></details>
      <div className="vp-grid" role="list" aria-label="موجودی">
        <div className="card vp-stat" role="listitem"><b className="vp-fin-amt">{toman(b.payable)}</b>قابل تسویه</div>
        <div className="card vp-stat" role="listitem"><b className="vp-fin-amt">{toman(b.pending)}</b>در انتظار پایان مهلت مرجوعی</div>
        <div className="card vp-stat" role="listitem"><b className="vp-fin-amt">{toman(b.in_payout)}</b>در دستهٔ تسویه</div>
        <div className="card vp-stat" role="listitem"><b className="vp-fin-amt">{toman(b.paid)}</b>واریز‌شده تا امروز</div>
        {fin.wallet_mode && b.deposit ? <div className="card vp-stat" role="listitem"><b className="vp-fin-amt">{toman(b.deposit)}</b>واریزهای فروشنده</div> : null}
        {fin.wallet_mode && b.gift ? <div className="card vp-stat" role="listitem"><b className="vp-fin-amt">{toman(b.gift)}</b>هدیهٔ غیرقابل برداشت</div> : null}
      </div>

      {fin.wallet_mode && ['1', 'true', 'yes', 'on'].includes(
        (process.env.NEXT_PUBLIC_FEATURE_WALLET_OFFERS || '').toLowerCase(),
      ) && <PlatformOffersPanel />}

      {fin.wallet_mode && (b.debt_toman || Math.max(0, -b.payable)) > 0 &&
        <Msg kind="err" text={`بدهی کیف پول: ${toman(b.debt_toman ?? Math.max(0, -b.payable))}. واریز فروشنده ابتدا این بدهی را تسویه می‌کند.`} />}

      {fin.wallet_mode && <section className="card stack" aria-labelledby="fin-deposit">
        <h2 id="fin-deposit" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>واریز برای تسویه یا شارژ حساب</h2>
        <p className="muted" style={{ margin: 0 }}>واریز در سطل جدا ثبت می‌شود و قابل برداشت نیست. اگر بدهی داشته باشید، ابتدا از همین واریز تسویه می‌شود.</p>
        <form className="row" onSubmit={(event) => void submitDeposit(event)}>
          <label className="stack" htmlFor="deposit-amount">مبلغ به تومان
            <input id="deposit-amount" className="input" type="number" min="1" step="1" inputMode="numeric"
              value={depositAmount} onChange={(event) => setDepositAmount(event.target.value)} required />
          </label>
          <label className="stack" htmlFor="deposit-gateway">درگاه پرداخت
            <select id="deposit-gateway" className="input" value={gateway} onChange={(event) => setGateway(event.target.value)} required>
              {gateways.map((item) => <option key={item.code} value={item.code}>{item.name_fa}</option>)}
            </select>
          </label>
          <button className="btn" disabled={depositBusy || gateways.length === 0 || !profile.catalog_vendor_id}>
            {depositBusy ? 'در حال انتقال…' : 'ادامه به پرداخت'}
          </button>
        </form>
        {depositMessage && <p role="status" className="muted">{depositMessage}</p>}
      </section>}

      {!!fin.gift_campaigns?.length && <section className="card stack" aria-labelledby="fin-gifts">
        <h2 id="fin-gifts" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>کمپین‌های فعال برای شما</h2>
        {fin.gift_campaigns.map((campaign) => <article className="card stack" key={campaign.id}>
          <strong>{campaign.name_fa}</strong>
          <p className="muted" style={{ margin: 0 }}>تا {jalaliDate(campaign.ends_on)}</p>
          {campaign.trigger === 'topup_bonus' && <p className="muted" style={{ margin: 0 }}>
            {campaign.fixed_amount !== null ? `هدیهٔ ثابت ${toman(campaign.fixed_amount)}` : `هدیهٔ ${faNum(campaign.bonus_bp || 0)} واحد پایه از مبلغ واریز`}
            {campaign.min_topup_toman !== null ? `، حداقل واریز ${toman(campaign.min_topup_toman)}` : ''}
          </p>}
          {campaign.gift_valid_days !== null && <p className="muted" style={{ margin: 0 }}>هدیهٔ دریافتی تا {faNum(campaign.gift_valid_days)} روز قابل استفاده است.</p>}
        </article>)}
      </section>}

      {!fin.wallet_mode && <section className="card stack" aria-labelledby="fin-sum">
        <h2 id="fin-sum" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>جمع حساب</h2>
        <dl className="vp-money-lines">
          <div><dt>فروش کالا</dt><dd>{toman(t.sales)}</dd></div>
          <div><dt>کمیسیون فروشگاه <span className="muted">(فقط روی مبلغ کالا، نه هزینهٔ ارسال)</span></dt><dd>{signed(t.commission)}</dd></div>
          <div><dt>کارمزد ثابت خدمات <span className="muted">(به ازای هر سفارش با انبار/ارسال فروشگاه)</span></dt><dd>{signed(t.service_fees)}</dd></div>
          {t.shipping ? <div><dt>هزینهٔ ارسال (ارسال با شما)</dt><dd>{toman(t.shipping)}</dd></div> : null}
          {t.refunds ? <div><dt>مرجوعی‌ها</dt><dd>{signed(t.refunds)}</dd></div> : null}
          {t.adjustments ? <div><dt>اصلاحیه‌ها</dt><dd>{signed(t.adjustments)}</dd></div> : null}
          <div className="total"><dt>سهم شما</dt><dd>{signed(t.sales + t.commission + t.service_fees + t.shipping + t.refunds + t.adjustments)}</dd></div>
        </dl>
      </section>}

      <section className="card stack" aria-labelledby="fin-acct">
        <h2 id="fin-acct" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>حساب تسویه</h2>
        {fin.payout_account.iban_masked
          ? <div>{fin.payout_account.holder_name}{fin.payout_account.bank_name ? ` — ${fin.payout_account.bank_name}` : ''} — <span dir="ltr">{fin.payout_account.iban_masked}</span></div>
          : <Msg kind="err" text="شبای تسویه ثبت نشده است؛ تا ثبت آن، واریز انجام نمی‌شود." />}
        <div><Link href="/onboarding" className="muted">ویرایش در «فروشگاه و مدارک»</Link></div>
      </section>

      {fin.wallet_mode && fin.withdrawals_enabled && <section className="card stack" aria-labelledby="fin-withdraw">
        <h2 id="fin-withdraw" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>درخواست برداشت</h2>
        <p className="muted" style={{ margin: 0 }}>فقط موجودی قابل تسویه قابل برداشت است؛ واریز و هدیه وارد این درخواست نمی‌شود.</p>
        {fin.withdrawal_rules?.min_toman ? <p className="muted">حداقل درخواست: {toman(fin.withdrawal_rules.min_toman)}</p> : null}
        <form className="row" onSubmit={(event) => void submitWithdrawal(event)}>
          <label className="stack" htmlFor="withdrawal-amount">مبلغ به تومان
            <input id="withdrawal-amount" className="input" type="number" min="1" step="1" inputMode="numeric"
              value={withdrawalAmount} onChange={(event) => setWithdrawalAmount(event.target.value)} required />
          </label>
          <button className="btn" disabled={withdrawalBusy || !fin.payout_account.iban_masked}>
            {withdrawalBusy ? 'در حال ثبت…' : 'ثبت درخواست'}
          </button>
        </form>
        {withdrawalMessage && <p role="status" className="muted">{withdrawalMessage}</p>}
      </section>}

      <section className="stack" aria-labelledby="fin-pay">
        <h2 id="fin-pay" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>تسویه‌ها</h2>
        {fin.payouts.length === 0 ? <Empty title="هنوز تسویه‌ای انجام نشده است" body="تسویه‌ها دسته‌ای و دستی انجام می‌شوند." /> : (
          <div className="vp-table-wrap"><table className="table vp-rtable">
            <thead><tr><th scope="col">شماره</th><th scope="col">تاریخ</th><th scope="col">مبلغ</th><th scope="col">کارمزد خدمات</th><th scope="col">وضعیت</th><th scope="col">مرجع بانکی</th></tr></thead>
            <tbody>{fin.payouts.map((p) => (
              <tr key={p.id}>
                <td data-label="شماره">#{faNum(p.id)}</td>
                <td data-label="تاریخ">{dt(p.paid_at || p.created_at)}</td>
                <td data-label="مبلغ">{toman(p.amount_toman)}</td>
                <td data-label="کارمزد خدمات">{signed(p.breakdown?.service_fees || 0)}</td>
                <td data-label="وضعیت"><span className={`vp-pill ${p.status === 'paid' ? 'delivered' : ''}`}>{PAYOUT_FA[p.status] || p.status}</span></td>
                <td data-label="مرجع بانکی"><span dir="ltr">{p.bank_reference || '—'}</span></td>
              </tr>))}</tbody>
          </table></div>)}
      </section>

      <section className="stack" aria-labelledby="fin-ent">
        <h2 id="fin-ent" style={{ margin: 0, fontSize: 'var(--text-lg)' }}>گردش حساب</h2>
        {fin.entries.length === 0 ? <Empty title="هنوز گردشی ثبت نشده است" body="پس از پرداخت اولین سفارش، سهم شما این‌جا نمایش داده می‌شود." /> : (
          <div className="vp-table-wrap"><table className="table vp-rtable">
            <thead><tr><th scope="col">سفارش</th><th scope="col">کانال</th><th scope="col">شرح</th><th scope="col">مبلغ</th><th scope="col">وضعیت</th><th scope="col">قابل تسویه از</th></tr></thead>
            <tbody>{fin.entries.map((e) => (
              <tr key={e.id}>
                <td data-label="سفارش">{e.vendor_order_id ? <Link href={`/orders/${e.vendor_order_id}`}>#{faNum(e.vendor_order_id)}</Link> : e.order_id > 0 ? `#${faNum(e.order_id)}` : e.txn_id ? `تراکنش #${faNum(e.txn_id)}` : `#${faNum(e.id)}`}</td>
                <td data-label="کانال">{e.channel === 'wholesale' ? 'عمده' : e.channel === 'retail' ? 'خرده' : '—'}</td>
                <td data-label="شرح">{e.kind_fa}{e.note_fa && e.note_fa !== e.kind_fa ? <span className="muted"> — {e.note_fa}</span> : null}</td>
                <td data-label="مبلغ" className={e.amount_toman < 0 ? 'vp-neg' : ''}>{signed(e.amount_toman)}</td>
                <td data-label="وضعیت"><span className={`vp-pill ${e.status === 'payable' || e.status === 'paid' ? 'delivered' : ''}`}>{STATUS_FA[e.status] || e.status}</span></td>
                <td data-label="قابل تسویه از">{e.status === 'pending' ? (e.payable_at ? dt(e.payable_at) : 'پس از تحویل') : '—'}</td>
              </tr>))}</tbody>
          </table></div>)}
      </section>
    </div>
  );
}
