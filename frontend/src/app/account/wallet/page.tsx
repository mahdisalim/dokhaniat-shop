'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import PlatformOffersPanel from '@/components/account/PlatformOffersPanel';
import { FEATURES } from '@/lib/features';

type WalletFinance = {
  wallet_enabled: boolean;
  balance_toman: number;
  balances: { topup: number; gift: number; refund: number };
  topup: { enabled: boolean; min_toman: number | null; max_toman: number | null; max_balance_toman: number | null };
  gift_campaigns?: { id: number; name_fa: string; trigger: string; starts_on: string; ends_on: string;
    gift_valid_days: number | null; min_topup_toman: number | null; bonus_bp: number | null; fixed_amount: number | null }[];
};
type Gateway = { code: string; name_fa: string; is_enabled: boolean };
type Refunds = {
  ledger: { entry_id: number; order_id: number; transaction_id: number; amount_toman: number;
    destination: 'wallet' | 'card_pending'; can_return_to_card: boolean; created_at: string | null }[];
  payments: { id: number; order_id: number; purpose: string; amount_toman: number; status: string;
    destination: 'wallet' | 'card_pending'; transaction_id: number | null; created_at: string | null }[];
};
const jalaliDate = (value: string) => new Date(`${value}T12:00:00Z`).toLocaleDateString('fa-IR-u-ca-persian', { timeZone: 'UTC' });
const asciiDigits = (value: string) => value.replace(/[۰-۹٠-٩]/g, (digit) => {
  const code = digit.charCodeAt(0);
  return String(code >= 0x06f0 ? code - 0x06f0 : code - 0x0660);
});
const formatAmountInput = (value: string) => value
  ? new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 0 }).format(Number(value))
  : '';

export default function AccountWalletPage() {
  const toast = useToast();
  const [wallet, setWallet] = useState<WalletFinance | null>(null);
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [gatewayCode, setGatewayCode] = useState('');
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [refunds, setRefunds] = useState<Refunds>({ ledger: [], payments: [] });
  const [refundBusy, setRefundBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!FEATURES.wallet) return;
    let cancelled = false;
    api<WalletFinance>('/wallet/me/finance')
      .then((result) => { if (!cancelled) { setWallet(result); setUnavailable(false); } })
      .catch(() => { if (!cancelled) setUnavailable(true); });
    api<Refunds>('/payments/me/refunds')
      .then((result) => { if (!cancelled) setRefunds(result); })
      .catch(() => { if (!cancelled) setRefunds({ ledger: [], payments: [] }); });
    api<Gateway[]>('/payments/gateways', { auth: false })
      .then((items) => {
        if (cancelled) return;
        const enabled = items.filter((item) => item.is_enabled);
        setGateways(enabled);
        if (enabled[0]) setGatewayCode(enabled[0].code);
      })
      .catch(() => { if (!cancelled) setGateways([]); });

    const query = new URLSearchParams(window.location.search);
    if (query.get('topup') === 'paid') {
      toast.push(query.get('pending') === '1'
        ? 'پرداخت تأیید شد؛ ثبت شارژ کیف پول در حال تکمیل است.'
        : 'کیف پول با موفقیت شارژ شد.', 'ok');
    } else if (query.get('topup') === 'failed') {
      toast.push('پرداخت شارژ انجام نشد.', 'danger');
    }
    return () => { cancelled = true; };
  }, [toast]);

  async function refreshRefunds() {
    const result = await api<Refunds>('/payments/me/refunds');
    setRefunds(result);
  }

  async function returnRefundToCard(transactionId: number) {
    setRefundBusy(`card:${transactionId}`);
    try {
      await api(`/wallet/me/refunds/${transactionId}/card`, { method: 'POST' });
      await Promise.all([
        refreshRefunds(),
        api<WalletFinance>('/wallet/me/finance').then(setWallet),
      ]);
      toast.push('درخواست بازپرداخت کارت ثبت شد و در صف بررسی قرار گرفت.', 'ok');
    } catch (error: any) {
      toast.push(String(error?.message || error), 'danger');
    } finally {
      setRefundBusy(null);
    }
  }

  async function returnPaymentToWallet(paymentId: number) {
    setRefundBusy(`wallet:${paymentId}`);
    try {
      await api(`/payments/me/refunds/payments/${paymentId}/wallet`, { method: 'POST' });
      await Promise.all([
        refreshRefunds(),
        api<WalletFinance>('/wallet/me/finance').then(setWallet),
      ]);
      toast.push('بازپرداخت به کیف پول اضافه شد.', 'ok');
    } catch (error: any) {
      toast.push(String(error?.message || error), 'danger');
    } finally {
      setRefundBusy(null);
    }
  }

  async function startTopup() {
    if (!wallet?.topup.enabled || !gatewayCode) return;
    const toman = Number(amount);
    if (!Number.isSafeInteger(toman) || toman <= 0
      || (wallet.topup.min_toman !== null && toman < wallet.topup.min_toman)
      || (wallet.topup.max_toman !== null && toman > wallet.topup.max_toman)) {
      toast.push('مبلغ باید در بازهٔ مجاز شارژ باشد.', 'danger');
      return;
    }
    setBusy(true);
    try {
      const key = `topup-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      const payment = await api<{ redirect_url: string }>('/payments/pay', {
        method: 'POST',
        body: JSON.stringify({ order_id: 0, purpose: 'wallet_topup', amount_toman: toman,
          gateway_code: gatewayCode, idempotency_key: key }),
      });
      window.location.assign(payment.redirect_url);
    } catch (error: any) {
      toast.push(String(error?.message || error), 'danger');
      setBusy(false);
    }
  }

  if (unavailable) return <main className="container stack" style={{ paddingBlock: 32 }}>
    <h1>کیف پول</h1><div className="card"><p>کیف پول فعلاً در دسترس نیست.</p></div>
  </main>;
  if (!wallet) return <main className="container stack" style={{ paddingBlock: 32 }}>
    <h1>کیف پول</h1><div className="card skeleton" style={{ height: 190 }} />
  </main>;

  return <main className="container stack fade-up" style={{ paddingBlock: 32 }}>
    <header className="card stack">
      <h1 style={{ margin: 0 }}>کیف پول من</h1>
      <p className="muted" style={{ margin: 0 }}>موجودی و شارژ کیف پول را از اینجا مدیریت کنید.</p>
      <strong className="price">موجودی کل: {formatToman(wallet.balance_toman)} تومان</strong>
      <div className="row" style={{ flexWrap: 'wrap', gap: 12 }}>
        <span className="badge">شارژ: {formatToman(wallet.balances.topup)} تومان</span>
        <span className="badge">هدیه: {formatToman(wallet.balances.gift)} تومان</span>
        <span className="badge">بازگشت وجه: {formatToman(wallet.balances.refund)} تومان</span>
      </div>
    </header>

    {(refunds.ledger.length > 0 || refunds.payments.length > 0) && <section className="card stack" aria-labelledby="wallet-refunds-title">
      <h2 id="wallet-refunds-title" style={{ margin: 0 }}>بازپرداخت‌ها</h2>
      {refunds.ledger.map((refund) => <article className="row" key={`ledger:${refund.entry_id}`}
        style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 12, borderTop: '1px solid var(--line)', paddingTop: 12 }}>
        <div className="stack" style={{ gap: 4 }}>
          <strong>سفارش #{refund.order_id} · {formatToman(refund.amount_toman)} تومان</strong>
          <span className="muted">{refund.destination === 'wallet' ? 'در موجودی بازپرداخت کیف پول است.' : 'در صف بازپرداخت کارت قرار دارد.'}</span>
        </div>
        {refund.destination === 'wallet' && refund.can_return_to_card && <button className="btn" onClick={() => returnRefundToCard(refund.transaction_id)}
          disabled={refundBusy !== null}>
          {refundBusy === `card:${refund.transaction_id}` ? 'در حال ثبت…' : 'بازگشت به کارت'}
        </button>}
      </article>)}
      {refunds.payments.map((refund) => <article className="row" key={`payment:${refund.id}`}
        style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 12, borderTop: '1px solid var(--line)', paddingTop: 12 }}>
        <div className="stack" style={{ gap: 4 }}>
          <strong>{refund.order_id > 0 ? `سفارش #${refund.order_id}` : 'پرداخت کیف پول'} · {formatToman(refund.amount_toman)} تومان</strong>
          <span className="muted">{refund.destination === 'wallet' ? 'به کیف پول برگشته است.' : 'بازپرداخت کارت در انتظار بررسی است.'}</span>
        </div>
        {refund.status === 'paid_needs_refund' && <button className="btn" onClick={() => returnPaymentToWallet(refund.id)}
          disabled={refundBusy !== null}>
          {refundBusy === `wallet:${refund.id}` ? 'در حال ثبت…' : 'انتقال به کیف پول'}
        </button>}
        {refund.status === 'refunded' && refund.destination === 'wallet' && refund.transaction_id !== null && <button className="btn"
          onClick={() => returnRefundToCard(refund.transaction_id!)} disabled={refundBusy !== null}>
          {refundBusy === `card:${refund.transaction_id}` ? 'در حال ثبت…' : 'بازگشت به کارت'}
        </button>}
      </article>)}
    </section>}

    {wallet.topup.enabled && wallet.topup.min_toman !== null ? <section className="card stack" aria-labelledby="wallet-topup-title">
      <h2 id="wallet-topup-title" style={{ margin: 0 }}>شارژ کیف پول</h2>
      {wallet.topup.max_toman !== null ? <p className="muted" style={{ margin: 0 }}>
        مبلغ هر شارژ از {formatToman(wallet.topup.min_toman)} تا {formatToman(wallet.topup.max_toman)} تومان است.
        شارژ کیف پول قابل برداشت نیست و فقط در خریدهای سایت استفاده می‌شود.
      </p> : wallet.topup.min_toman > 1 ? <p className="muted" style={{ margin: 0 }}>
        حداقل مبلغ شارژ {formatToman(wallet.topup.min_toman)} تومان است.
        شارژ کیف پول قابل برداشت نیست و فقط در خریدهای سایت استفاده می‌شود.
      </p> : <p className="muted" style={{ margin: 0 }}>
        شارژ کیف پول قابل برداشت نیست و فقط در خریدهای سایت استفاده می‌شود.
      </p>}
      {gateways.length > 0 ? <>
        <label className="label" htmlFor="wallet-topup-amount">مبلغ شارژ به تومان</label>
        <input id="wallet-topup-amount" className="input" type="text" inputMode="numeric" dir="ltr"
          value={formatAmountInput(amount)}
          onChange={(event) => setAmount(asciiDigits(event.target.value).replace(/\D/g, ''))} />
        <label className="label" htmlFor="wallet-topup-gateway">درگاه پرداخت</label>
        <select id="wallet-topup-gateway" className="input" value={gatewayCode}
          onChange={(event) => setGatewayCode(event.target.value)}>
          {gateways.map((item) => <option key={item.code} value={item.code}>{item.name_fa}</option>)}
        </select>
        <button className="btn" onClick={startTopup} disabled={busy || !amount || !gatewayCode}>
          {busy ? 'در حال انتقال…' : 'ادامه و پرداخت'}
        </button>
      </> : <p className="muted" role="status">درگاه پرداخت فعلاً در دسترس نیست.</p>}
    </section> : <section className="card">
      <h2 style={{ marginTop: 0 }}>شارژ کیف پول غیرفعال است</h2>
      <p className="muted" style={{ marginBottom: 0 }}>شارژ کیف پول هنوز توسط مدیر فعال نشده است.</p>
    </section>}
    {!!wallet.gift_campaigns?.length && <section className="card stack" aria-labelledby="wallet-gifts-title">
      <h2 id="wallet-gifts-title" style={{ margin: 0 }}>کمپین‌های فعال برای شما</h2>
      {wallet.gift_campaigns.map((campaign) => <article className="card stack" key={campaign.id}>
        <strong>{campaign.name_fa}</strong>
        <p className="muted" style={{ margin: 0 }}>اعتبار تا {jalaliDate(campaign.ends_on)}</p>
        {campaign.trigger === 'topup_bonus' && <p className="muted" style={{ margin: 0 }}>
          {campaign.fixed_amount !== null ? `هدیهٔ ثابت ${formatToman(campaign.fixed_amount)} تومان` : `هدیهٔ ${new Intl.NumberFormat('fa-IR').format(campaign.bonus_bp || 0)} واحد پایه از مبلغ شارژ`}
          {campaign.min_topup_toman !== null ? `، حداقل شارژ ${formatToman(campaign.min_topup_toman)} تومان` : ''}
        </p>}
        {campaign.gift_valid_days !== null && <p className="muted" style={{ margin: 0 }}>هدیهٔ دریافتی تا {new Intl.NumberFormat('fa-IR').format(campaign.gift_valid_days)} روز قابل استفاده است.</p>}
      </article>)}
    </section>}
    {['1', 'true', 'yes', 'on'].includes((process.env.NEXT_PUBLIC_FEATURE_WALLET_OFFERS || '').toLowerCase())
      && <PlatformOffersPanel />}
  </main>;
}
