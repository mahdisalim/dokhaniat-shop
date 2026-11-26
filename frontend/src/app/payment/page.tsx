'use client';
import { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, validateSession } from '@/lib/api';
import { loginRequiredPath } from '@/lib/loginRequired';
import { t } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';

type Gateway = { code: string; name_fa: string };

function PaymentInner() {
  const sp = useSearchParams();
  const orderId = Number(sp.get('order_id') || 0);
  const router = useRouter();
  const toast = useToast();
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [code, setCode] = useState('fake');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const next = orderId ? `/payment?order_id=${orderId}` : '/payment';
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) { router.replace(loginRequiredPath(next, 'payment')); return; }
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
      const res = await api<{ redirect_url: string }>('/payments/pay', {
        method: 'POST',
        body: JSON.stringify({ order_id: orderId, gateway_code: code }),
      });
      toast.push('در حال انتقال به درگاه…', 'ok');
      window.location.href = res.redirect_url;
    } catch (e: any) {
      toast.push(String(e.message || e), 'danger');
      setBusy(false);
    }
  }

  return (
    <div className="card stack fade-up" style={{ maxWidth: 520, margin: '0 auto' }}>
      <h1 style={{ margin: 0 }}>{t.payment.title}</h1>
      <p className="muted">{t.payment.note}</p>
      <div className="badge">سفارش #{orderId || '—'}</div>
      <label className="label" htmlFor="gw">{t.payment.gateway}</label>
      <select id="gw" className="input" value={code} onChange={(e) => setCode(e.target.value)}>
        {gateways.map((g) => <option key={g.code} value={g.code}>{g.name_fa}</option>)}
      </select>
      <button className="btn lg block" onClick={pay} disabled={busy || !orderId}>{t.payment.pay}</button>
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
