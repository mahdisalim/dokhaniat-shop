'use client';
import { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, validateSession } from '@/lib/api';
import { loginRequiredPath } from '@/lib/loginRequired';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { formatToman } from '@/lib/i18n';
import { FEATURES } from '@/lib/features';
import { formatLeft, isUnpaid, useCountdown } from '@/components/account/PayAgain';

type PayOrder = { id: number; status: string; total_toman: number; paid_at?: string | null; payment_expires_at?: string | null };

/** One key per order + tab: double clicks / refresh reuse the same gateway attempt (Phase 3a). */
function idemKey(orderId: number, method: 'gateway' | 'wallet' = 'gateway') {
  const k = method === 'wallet' ? `pay-idem-wallet-${orderId}` : `pay-idem-${orderId}`;
  try {
    let v = sessionStorage.getItem(k);
    if (!v) {
      v = `o${orderId}-${method}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      sessionStorage.setItem(k, v);
    }
    return v;
  } catch { return undefined; }
}

type Gateway = { code: string; name_fa: string };
type WalletFinance = { pay_orders_enabled?: boolean; balance_toman?: number };

function PaymentInner() {
  const sp = useSearchParams();
  const orderId = Number(sp.get('order_id') || 0);
  const router = useRouter();
  const toast = useToast();
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [code, setCode] = useState('fake');
  const [busy, setBusy] = useState(false);
  const [order, setOrder] = useState<PayOrder | null>(null);
  const [blocked, setBlocked] = useState('');
  const [walletBalance, setWalletBalance] = useState<number | null>(null);
  const [payWithWallet, setPayWithWallet] = useState(false);
  const left = useCountdown(order?.payment_expires_at);

  useEffect(() => {
    let cancelled = false;
    const next = orderId ? `/payment?order_id=${orderId}` : '/payment';
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) { router.replace(loginRequiredPath(next, 'payment')); return; }
      if (orderId) {
        api<PayOrder>(`/orders/orders/${orderId}`).then((o) => {
          if (cancelled) return;
          setOrder(o);
          if (!isUnpaid(o)) setBlocked(o.paid_at ? 'این سفارش قبلاً پرداخت شده است.' : 'این سفارش دیگر قابل پرداخت نیست.');
          if (FEATURES.wallet) {
            api<WalletFinance>('/wallet/me/finance').then((wallet) => {
              if (!cancelled && wallet.pay_orders_enabled && Number(wallet.balance_toman || 0) >= Number(o.total_toman || 0)) {
                setWalletBalance(Number(wallet.balance_toman || 0));
              }
            }).catch(() => {});
          }
        }).catch(() => {});
      }
      api<Gateway[]>('/payments/gateways', { auth: false }).then((g) => {
        if (cancelled) return;
        setGateways(g);
        if (g[0]) setCode(g[0].code);
      }).catch((e) => { if (!cancelled) toast.push(String(e.message || e), 'danger'); });
    })();
    return () => { cancelled = true; };
  }, [router, toast, orderId]);

  async function pay() {
    setBusy(true);
    try {
      const method = payWithWallet ? 'wallet' : 'gateway';
      const res = await api<{ redirect_url: string }>('/payments/pay', {
        method: 'POST',
        body: JSON.stringify({ order_id: orderId, gateway_code: payWithWallet ? 'wallet' : code,
          idempotency_key: idemKey(orderId, method) }),
      });
      toast.push(payWithWallet ? 'پرداخت کیف پول ثبت شد.' : 'در حال انتقال به درگاه…', 'ok');
      window.location.href = res.redirect_url;
    } catch (e: any) {
      if (String(e?.code || '').startsWith('order_')) setBlocked(String(e.message || e));
      toast.push(String(e.message || e), 'danger');
      setBusy(false);
    }
  }

  return (
    <div className="card stack fade-up" style={{ maxWidth: 520, margin: '0 auto' }}>
      <h1 style={{ margin: 0 }}>{t.payment.title}</h1>
      <p className="muted">{t.payment.note}</p>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div className="badge">سفارش #{orderId || '—'}</div>
        {order && <strong className="price">{formatToman(order.total_toman)}</strong>}
      </div>
      {left !== null && !blocked && (left > 0
        ? <p className="muted" style={{ margin: 0 }}>مهلت پرداخت: <time dir="ltr" style={{ fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>{formatLeft(left)}</time> — پس از آن سفارش خودکار لغو می‌شود.</p>
        : <p className="pay-result bad" role="alert" style={{ margin: 0 }}>مهلت پرداخت این سفارش تمام شده است؛ سفارش را دوباره ثبت کنید.</p>)}
      {blocked && <p className="pay-result bad" role="alert" style={{ margin: 0 }}>{blocked} <a href="/account/orders">سفارش‌های من</a></p>}
      {walletBalance !== null && (
        <div className="stack" style={{ gap: 8 }}>
          <label className="row" style={{ justifyContent: 'flex-start', gap: 10, border: '1px solid var(--line)', borderRadius: 12, padding: 12 }}>
            <input type="radio" name="payment-method" checked={payWithWallet} onChange={() => setPayWithWallet(true)} />
            <span>پرداخت کامل با کیف پول <span className="muted">(موجودی: {formatToman(walletBalance)})</span></span>
          </label>
          <label className="row" style={{ justifyContent: 'flex-start', gap: 10 }}>
            <input type="radio" name="payment-method" checked={!payWithWallet} onChange={() => setPayWithWallet(false)} />
            <span>پرداخت کامل از درگاه</span>
          </label>
        </div>
      )}
      {!payWithWallet && <>
        <label className="label" htmlFor="gw">{t.payment.gateway}</label>
        <select id="gw" className="input" value={code} onChange={(e) => setCode(e.target.value)}>
          {gateways.map((g) => <option key={g.code} value={g.code}>{g.name_fa}</option>)}
        </select>
      </>}
      <button className="btn lg block" onClick={pay} disabled={busy || !orderId || !!blocked || (left !== null && left <= 0)}>{t.payment.pay}</button>
    </div>
  );
}

export default function PaymentPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 220 }} />}>
      <PaymentInner />
    </Suspense>
  );
}
