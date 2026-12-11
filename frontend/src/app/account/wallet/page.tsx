'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { FEATURES } from '@/lib/features';

type WalletFinance = {
  wallet_enabled: boolean;
  balance_toman: number;
  balances: { topup: number; gift: number; refund: number };
  topup: { enabled: boolean; min_toman: number | null; max_toman: number; max_balance_toman: number | null };
};
type Gateway = { code: string; name_fa: string; is_enabled: boolean };

export default function AccountWalletPage() {
  const toast = useToast();
  const [wallet, setWallet] = useState<WalletFinance | null>(null);
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [gatewayCode, setGatewayCode] = useState('');
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState(false);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    if (!FEATURES.wallet) return;
    let cancelled = false;
    api<WalletFinance>('/wallet/me/finance')
      .then((result) => { if (!cancelled) { setWallet(result); setUnavailable(false); } })
      .catch(() => { if (!cancelled) setUnavailable(true); });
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

  async function startTopup() {
    if (!wallet?.topup.enabled || !wallet.topup.min_toman || !gatewayCode) return;
    const toman = Number(amount);
    if (!Number.isSafeInteger(toman) || toman < wallet.topup.min_toman || toman > wallet.topup.max_toman) {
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

    {wallet.topup.enabled && wallet.topup.min_toman !== null ? <section className="card stack" aria-labelledby="wallet-topup-title">
      <h2 id="wallet-topup-title" style={{ margin: 0 }}>شارژ کیف پول</h2>
      <p className="muted" style={{ margin: 0 }}>
        مبلغ هر شارژ از {formatToman(wallet.topup.min_toman)} تا {formatToman(wallet.topup.max_toman)} تومان است.
        شارژ کیف پول قابل برداشت نیست و فقط در خریدهای سایت استفاده می‌شود.
      </p>
      {gateways.length > 0 ? <>
        <label className="label" htmlFor="wallet-topup-amount">مبلغ شارژ به تومان</label>
        <input id="wallet-topup-amount" className="input" type="number" inputMode="numeric" dir="ltr"
          min={wallet.topup.min_toman} max={wallet.topup.max_toman} step={1} value={amount}
          onChange={(event) => setAmount(event.target.value)} />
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
      <p className="muted" style={{ marginBottom: 0 }}>برای فعال شدن شارژ، حداقل، حداکثر و سقف موجودی باید توسط مدیر تنظیم شود.</p>
    </section>}
  </main>;
}
