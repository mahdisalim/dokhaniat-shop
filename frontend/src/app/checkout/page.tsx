'use client';
import { Suspense, useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, validateSession } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useToast } from '@/context/ToastContext';
import { loginRequiredPath } from '@/lib/loginRequired';
import type { Quote } from '@/lib/quotes';
import dynamic from 'next/dynamic';
import { FEATURES } from '@/lib/features';
import type { DeliveryOptions } from '@/lib/delivery';

const DeliveryStep = dynamic(() => import('@/components/checkout/DeliveryStep'), {
  loading: () => <div className="card skeleton" style={{ height: 180 }} />,
});

type Addr = { id: number; label: string; full_name: string; phone: string; city: string; line1: string; postal_code: string; is_default: boolean };
type CartItem = { product_id?: number; name_fa: string; qty: number; unit_price_toman: number; unavailable?: boolean; old_price_toman?: number | null; notices?: { message_fa: string }[] };
type Cart = { items: CartItem[]; total_toman: number; checkout_blocked?: boolean; has_changes?: boolean; changes_summary?: { message_fa: string; name_fa?: string }[] };

type ShipMethod = { code: string; label_fa: string; fee_toman: number; free_over_toman: number | null; note_fa?: string };
type CheckoutConfig = {
  shipping: { enabled: boolean; methods: ShipMethod[] };
  vat: { enabled: boolean; percent: number; apply_to_shipping: boolean; label_fa: string };
  official_invoice: { enabled: boolean };
  compliance?: { age_confirm_required: boolean; age_confirm_text_fa: string };
};
// ⚖ placeholder: final wording needs legal review (admin can override it in settings)
const AGE_TEXT_FA = 'تأیید می‌کنم که ۱۸ سال یا بیشتر سن دارم و هنگام تحویل، در صورت درخواست، مدرک شناسایی نشان می‌دهم.';
type Breakdown = { items_total_toman: number; discount_toman: number; shipping_toman: number; shipping_label_fa: string; vat_percent: number; vat_toman: number; total_toman: number };
const BUYER_FIELDS: [string, string, boolean][] = [
  ['company_name', 'نام شرکت', true], ['national_id', 'شناسه ملی (۱۱ رقم)', true], ['economic_code', 'کد اقتصادی', false],
  ['registration_no', 'شماره ثبت', false], ['postal_code', 'کد پستی (۱۰ رقم)', false], ['address', 'نشانی ثبت‌شده', false],
];

const ADDR_LABELS: Record<string, string> = {
  full_name: 'نام و نام خانوادگی گیرنده', phone: 'شمارهٔ موبایل', city: 'شهر', line1: 'نشانی کامل', postal_code: 'کد پستی',
};
const ADDR_AUTOCOMPLETE: Record<string, string> = {
  full_name: 'name', phone: 'tel', city: 'address-level2', line1: 'street-address', postal_code: 'postal-code',
};

function CheckoutInner() {
  const router = useRouter();
  const sp = useSearchParams();
  const channel = FEATURES.wholesale && sp.get('channel') === 'wholesale' ? 'wholesale' : 'retail';
  const cartSuffix = channel === 'wholesale' ? '?channel=wholesale' : '';
  const quoteId = channel === 'retail' ? Number(sp.get('quote_id') || 0) || null : null;
  const toast = useToast();
  const [step, setStep] = useState(1);
  const [cart, setCart] = useState<Cart | null>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [addrs, setAddrs] = useState<Addr[]>([]);
  const [addrId, setAddrId] = useState<number | null>(null);
  const [form, setForm] = useState({ full_name: '', phone: '', city: '', line1: '', postal_code: '', label: 'خانه' });
  const [shipping, setShipping] = useState('standard');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState('');
  const [codeMsg, setCodeMsg] = useState('');
  const [codeDisc, setCodeDisc] = useState(0);
  const [cfg, setCfg] = useState<CheckoutConfig | null>(null);
  const [breakdown, setBreakdown] = useState<Breakdown | null>(null);
  const [buyerType, setBuyerType] = useState<'individual' | 'company'>('individual');
  const [profileIdLast4,setProfileIdLast4]=useState('');
  const [buyer, setBuyer] = useState<Record<string, string>>({});
  const acked = useRef(false);
  const [ageOk, setAgeOk] = useState(false);
  const [blockMsg, setBlockMsg] = useState('');
  // Phase 2b: delivery mode per seller (cart checkout; quotes keep the single store method)
  const [dlv, setDlv] = useState<DeliveryOptions | null>(null);
  const [vendorModes, setVendorModes] = useState<Record<string, string>>({});

  useEffect(() => {
    api<CheckoutConfig>('/orders/checkout-config', { auth: false }).then((c) => {
      setCfg(c);
      if (c.shipping.enabled && c.shipping.methods.length) setShipping(c.shipping.methods[0].code);
    }).catch(() => setCfg(null));
  }, []);

  useEffect(() => {
    let cancelled = false;
    const next = quoteId ? `/checkout?quote_id=${quoteId}` : `/checkout${cartSuffix}`;
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) {
        router.replace(loginRequiredPath(next, 'checkout'));
        return;
      }
      runCheckoutLoad();
    })();
    return () => { cancelled = true; };
    function runCheckoutLoad() {
    if (quoteId) {
      api<Quote>(`/orders/quotes/${quoteId}`).then((q) => {
        setQuote(q);
        if (q.discount_code) { setCode(q.discount_code); setCodeDisc(q.discount_code_toman || 0); }
      }).catch((e) => toast.push(String(e.message || e), 'danger'));
    } else {
      api<Cart>(`/orders/cart${cartSuffix}`).then(setCart).catch(() => {});
    }
      if (cartSuffix.includes('wholesale') && !quoteId) {
        api<Record<string, string> | null>('/orders/b2b/me').then((profile) => {
          if (cancelled || !profile) return;
          setProfileIdLast4(profile.national_id_last4 || '');
          setBuyer((current) => ({
            company_name: profile.company_name || profile.business_name || '',
            registration_no: profile.registration_no || '', economic_code: profile.economic_code || '',
            postal_code: profile.postal_code || '', address: profile.address || '', ...current,
          }));
          if (profile.entity_type === 'company') setBuyerType('company');
        }).catch(() => {});
      }
      api<Addr[]>('/orders/addresses').then((a) => {
        setAddrs(a);
        const d = a.find((x) => x.is_default) || a[0];
        if (d) setAddrId(d.id);
      }).catch(() => {});
    }
  }, [router, quoteId, toast, cartSuffix]);

  useEffect(() => {
    if (quoteId || !cart?.has_changes || acked.current) return;
    acked.current = true;
    api<Cart>(`/orders/cart/ack${cartSuffix}`, { method: 'POST' }).catch(() => {});
  }, [cart?.has_changes, quoteId, cartSuffix]);

  const items = quote
    ? quote.lines.map((l) => ({ name_fa: l.name_fa, qty: l.qty, unit_price_toman: l.unit_price_toman, line_total: l.line_total_toman }))
    : (cart?.items || []).map((i) => ({ name_fa: i.name_fa, qty: i.qty, unit_price_toman: i.unit_price_toman, line_total: i.unit_price_toman * i.qty }));
  const itemsTotal = quote
    ? (quote.subtotal_toman ?? (quote.total_toman + (quote.manual_discount_toman || 0) + (quote.discount_code_toman || 0)))
    : (cart?.total_toman || 0);
  const discountTotal = quote ? ((quote.manual_discount_toman || 0) + (quote.discount_code_toman || 0)) : codeDisc;
  const basePayable = quote ? quote.total_toman : Math.max(0, (cart?.total_toman || 0) - codeDisc);
  const extrasOn = !!cfg && (cfg.shipping.enabled || cfg.vat.enabled);
  const multi = !quote;
  const payable = multi && dlv?.breakdown ? dlv.breakdown.total_toman : extrasOn && breakdown ? breakdown.total_toman : basePayable;

  useEffect(() => {
    if (!multi || step < 2 || !cart?.items.length) return;
    let cancelled = false;
    api<DeliveryOptions>('/orders/checkout/delivery-options', {
      method: 'POST',
      body: JSON.stringify({ channel, address_id: addrId, vendor_modes: vendorModes, shipping_method: shipping,
        discount_code: codeDisc > 0 && code.trim() ? code.trim() : undefined }),
    }).then((d) => { if (!cancelled) setDlv(d); })
      .catch((e) => { if (!cancelled) { setDlv(null); toast.push(String(e.message || e), 'danger'); } });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [multi, step, addrId, vendorModes, shipping, codeDisc, cart?.items.length, channel]);

  // #23: exact totals (shipping + VAT) from the server, same formula as the order.
  useEffect(() => {
    if (step !== 3 || !extrasOn || multi) { setBreakdown(null); return; }
    api<Breakdown>('/orders/checkout-quote', {
      method: 'POST',
      body: JSON.stringify({ items_total_toman: itemsTotal, discount_toman: discountTotal, shipping_method: shipping }),
      auth: false,
    }).then(setBreakdown).catch(() => setBreakdown(null));
  }, [step, extrasOn, itemsTotal, discountTotal, shipping, multi]);

  function validateAddr() {
    const e: Record<string, string> = {};
    if (!addrId) {
      if (!form.full_name.trim()) e.full_name = 'نام لازم است';
      if (!/^09\d{9}$/.test(form.phone.replace(/\s/g, ''))) e.phone = 'موبایل معتبر (09…)';
      if (!form.city.trim()) e.city = 'شهر لازم است';
      if (form.line1.trim().length < 8) e.line1 = 'آدرس کامل‌تر وارد کنید';
    }
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function next() {
    if (step === 1) {
      if (!validateAddr()) return;
      if (!addrId) {
        const a = await api<Addr>('/orders/addresses', { method: 'POST', body: JSON.stringify({ ...form, is_default: true }) });
        setAddrId(a.id);
        setAddrs((xs) => [a, ...xs]);
      }
      setStep(2);
    } else if (step === 2) {
      if (multi && dlv?.unavailable?.length) {
        toast.push(`برای این فروشنده(ها) روش تحویلی در دسترس نیست: ${dlv.unavailable.join('، ')}`, 'danger');
        return;
      }
      setStep(3);
    }
  }

  async function applyCode() {
    setCodeMsg('');
    try {
      if (quote) {
        const q = await api<Quote>(`/orders/quotes/${quote.id}/apply-code`, { method: 'POST', body: JSON.stringify({ code }) });
        setQuote(q);
        setCodeDisc(q.discount_code_toman || 0);
        setCodeMsg('کد اعمال شد');
      } else {
        const r2 = await api<{ discount_toman: number; code: string }>(`/orders/discount-codes/validate?amount_toman=${cart?.total_toman || 0}`, {
          method: 'POST', body: JSON.stringify({ code }),
        });
        setCodeDisc(r2.discount_toman);
        setCodeMsg('کد اعمال شد');
      }
    } catch (e: any) {
      setCodeDisc(0);
      setCodeMsg(String(e.message || e));
    }
  }

  const ageNeeded = !!cfg?.compliance?.age_confirm_required;

  async function pay() {
    if (!quote && cart?.checkout_blocked) { toast.push('سبد شامل کالای ناموجود است. ابتدا آن را حذف کنید.', 'danger'); return; }
    if (ageNeeded && !ageOk) { setBlockMsg('برای ثبت سفارش، تأیید سن (۱۸ سال یا بیشتر) لازم است.'); return; }
    setBusy(true);
    setBlockMsg('');
    try {
      const chosen = addrs.find((a) => a.id === addrId);
      const shipping_address = chosen
        ? `${chosen.full_name} | ${chosen.phone} | ${chosen.city} | ${chosen.line1} | ${chosen.postal_code}`
        : `${form.full_name} | ${form.phone} | ${form.city} | ${form.line1}`;
      const order = await api<{ id: number }>('/orders/checkout', {
        method: 'POST',
        body: JSON.stringify({
          channel, shipping_address, shipping_method: shipping, address_id: addrId,
          vendor_modes: multi && dlv ? Object.fromEntries(dlv.groups.filter((g) => g.chosen).map((g) => [String(g.vendor_id), vendorModes[String(g.vendor_id)] || g.chosen])) : undefined,
          quote_id: quoteId || undefined,
          discount_code: (!quoteId && code.trim()) ? code.trim() : undefined,
          buyer: cfg?.official_invoice.enabled && buyerType === 'company' ? { buyer_type: 'company', ...buyer, use_profile_id: channel==='wholesale' && !!profileIdLast4 && !buyer.national_id } : undefined,
          age_confirmed: ageNeeded ? ageOk : undefined,
        }),
      });
      router.push(`/payment?order_id=${order.id}`);
    } catch (e: any) {
      // Phase 3a: rule violations stay visible next to the pay button, not only in a toast
      if (['qty_cap', 'age_confirm_required', 'rules_unavailable'].includes(e?.code)) setBlockMsg(String(e.message || e));
      toast.push(String(e.message || e), 'danger');
    } finally {
      setBusy(false);
    }
  }

  const steps = ['آدرس', 'ارسال', 'پرداخت'];

  return (
    <div className="stack fade-up checkout">
      <h1 style={{ margin: 0 }}>{quote ? `تسویه پیش‌فاکتور ${quote.quote_number}` : 'تکمیل خرید'}</h1>
      {quote && <p className="muted" style={{ margin: 0 }}>قیمت‌ها تا پایان اعتبار قفل شده‌اند{quote.seconds_remaining != null ? ` — ${quote.seconds_remaining > 0 ? 'معتبر' : 'منقضی'}` : ''}.</p>}
      {quote && (quote as any).stock_warning && (
        <div className="card" role="status" style={{ color: 'var(--color-danger)' }}>موجودی فعلی برخی اقلام کمتر از تعداد این پیش‌فاکتور است.</div>
      )}
      {!quoteId && cart?.changes_summary && cart.changes_summary.length > 0 && (
        <div className="card stack" role="status">
          <strong>سبد خرید شما به‌روز شد</strong>
          <ul style={{ margin: 0 }}>{cart.changes_summary.map((ch, i) => <li key={i}>{(ch as any).name_fa ? `${(ch as any).name_fa}: ` : ''}{ch.message_fa}</li>)}</ul>
        </div>
      )}
      {!quoteId && cart?.checkout_blocked && (
        <div className="card" role="alert" style={{ color: 'var(--color-danger)' }}>سبد شامل کالای ناموجود است. ابتدا آن را از سبد حذف کنید.</div>
      )}
      <div className="checkout-progress" role="progressbar" aria-label="مراحل تکمیل خرید" aria-valuenow={step} aria-valuemin={1} aria-valuemax={3}>
        {steps.map((s, i) => (
          <div key={s} className={`cp-step ${step === i + 1 ? 'active' : ''} ${step > i + 1 ? 'done' : ''}`}>
            <span className="cp-num">{i + 1}</span>
            <span>{s}</span>
          </div>
        ))}
      </div>

      {step === 1 && (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: 18 }}>آدرس ارسال</h2>
          {addrs.length > 0 && (
            <div className="stack">
              {addrs.map((a) => (
                <label key={a.id} className={`addr-card ${addrId === a.id ? 'active' : ''}`}>
                  <input type="radio" name="addr" checked={addrId === a.id} onChange={() => setAddrId(a.id)} />
                  <div>
                    <strong>{a.label}</strong> — {a.full_name}
                    <div className="muted">{a.city}، {a.line1}</div>
                  </div>
                </label>
              ))}
              <button type="button" className="btn secondary sm" onClick={() => setAddrId(null)}>آدرس جدید</button>
            </div>
          )}
          {!addrId && (
            <div className="stack">
              {(['full_name','phone','city','line1','postal_code'] as const).map((k) => (
                <div key={k}>
                  <label className="label" htmlFor={`addr-${k}`}>{ADDR_LABELS[k]}</label>
                  <input id={`addr-${k}`} className={`input ${errors[k] ? 'invalid' : ''}`}
                    dir={k === 'phone' || k === 'postal_code' ? 'ltr' : undefined}
                    inputMode={k === 'phone' || k === 'postal_code' ? 'numeric' : undefined}
                    autoComplete={ADDR_AUTOCOMPLETE[k]} aria-invalid={!!errors[k] || undefined}
                    value={(form as any)[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
                  {errors[k] && <div className="field-error">{errors[k]}</div>}
                </div>
              ))}
            </div>
          )}
          <button type="button" className="btn" onClick={next}>ادامه</button>
        </div>
      )}

      {step === 2 && (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: 18 }}>روش ارسال</h2>
          {multi ? (
            <DeliveryStep data={dlv} modes={vendorModes} shipping={shipping} itemsTotal={Math.max(0, itemsTotal - discountTotal)}
              onShipping={setShipping} onMode={(vid, m) => setVendorModes((x) => ({ ...x, [String(vid)]: m }))} />
          ) : cfg?.shipping.enabled && cfg.shipping.methods.length ? cfg.shipping.methods.map((m) => {
            const free = m.free_over_toman != null && Math.max(0, itemsTotal - discountTotal) >= m.free_over_toman;
            return (
              <label key={m.code} className={`addr-card ${shipping === m.code ? 'active' : ''}`}>
                <input type="radio" name="ship" checked={shipping === m.code} onChange={() => setShipping(m.code)} />
                <div className="stack" style={{ flex: 1, gap: 2 }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span>{m.label_fa}</span>
                    <span>{free || !m.fee_toman ? 'رایگان' : formatToman(m.fee_toman)}</span>
                  </div>
                  {m.note_fa ? <span className="muted" style={{ fontSize: 13 }}>{m.note_fa}</span> : null}
                  {m.free_over_toman != null && !free ? <span className="muted" style={{ fontSize: 13 }}>رایگان برای خرید بالای {formatToman(m.free_over_toman)}</span> : null}
                </div>
              </label>
            );
          }) : (
            <div className="addr-card active" role="note">
              <div className="stack" style={{ gap: 2 }}>
                <span>ارسال توسط فروشگاه</span>
                <span className="muted" style={{ fontSize: 13 }}>روش و زمان ارسال پس از ثبت سفارش با شما هماهنگ می‌شود.</span>
              </div>
            </div>
          )}
          <div className="row">
            <button type="button" className="btn secondary" onClick={() => setStep(1)}>بازگشت</button>
            <button type="button" className="btn" onClick={next}>ادامه</button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="card stack">
          <h2 style={{ margin: 0, fontSize: 18 }}>مرور و پرداخت</h2>
          {items.map((it, i) => (
            <div key={i} className="row" style={{ justifyContent: 'space-between' }}>
              <span>{it.name_fa} × {it.qty}</span>
              <span>{formatToman(it.line_total)}</span>
            </div>
          ))}
          {quote && quote.manual_discount_toman > 0 && (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span>تخفیف توافقی</span><span>− {formatToman(quote.manual_discount_toman)}</span>
            </div>
          )}
          <div className="stack">
            <label className="label" htmlFor="dcode">کد تخفیف</label>
            <div className="row" style={{ flexWrap: 'wrap' }}>
              <input id="dcode" className="input" dir="ltr" value={code} onChange={(e) => setCode(e.target.value)} disabled={!!quote && quote.status !== 'sent'} />
              <button type="button" className="btn secondary sm" onClick={applyCode} disabled={!code.trim()}>اعمال</button>
            </div>
            {codeMsg && <div className={codeDisc ? 'muted' : 'field-error'}>{codeMsg}</div>}
          </div>
          {codeDisc > 0 && !quote && (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span>کد تخفیف</span><span>− {formatToman(codeDisc)}</span>
            </div>
          )}
          {quote && quote.discount_code_toman > 0 && (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span>کد {quote.discount_code}</span><span>− {formatToman(quote.discount_code_toman)}</span>
            </div>
          )}
          {multi && dlv?.breakdown && (
            <>
              {dlv.groups.map((g) => {
                const m = vendorModes[String(g.vendor_id)] || g.chosen;
                const o = g.options.find((x) => (x.key || x.mode) === m);
                return o ? (
                  <div key={g.vendor_id} className="row" style={{ justifyContent: 'space-between' }}>
                    <span className="muted">{g.vendor_name_fa || 'فروشنده'}: {o.label_fa}</span>
                    <span className="muted">{o.platform ? '—' : o.fee_toman ? formatToman(o.fee_toman) : 'رایگان'}</span>
                  </div>
                ) : null;
              })}
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <span>هزینه ارسال</span>
                <span>{dlv.breakdown.shipping_toman ? formatToman(dlv.breakdown.shipping_toman) : 'رایگان'}</span>
              </div>
              {dlv.breakdown.vat_toman > 0 && (
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <span>{cfg?.vat.label_fa || 'مالیات بر ارزش افزوده'} ({dlv.breakdown.vat_percent.toLocaleString('fa-IR')}٪)</span>
                  <span>{formatToman(dlv.breakdown.vat_toman)}</span>
                </div>
              )}
            </>
          )}
          {!multi && extrasOn && breakdown && (breakdown.shipping_toman > 0 || breakdown.shipping_label_fa) && (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span>هزینه ارسال{breakdown.shipping_label_fa ? ` (${breakdown.shipping_label_fa})` : ''}</span>
              <span>{breakdown.shipping_toman ? formatToman(breakdown.shipping_toman) : 'رایگان'}</span>
            </div>
          )}
          {!multi && extrasOn && breakdown && breakdown.vat_toman > 0 && (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <span>{cfg?.vat.label_fa || 'مالیات بر ارزش افزوده'} ({breakdown.vat_percent.toLocaleString('fa-IR')}٪)</span>
              <span>{formatToman(breakdown.vat_toman)}</span>
            </div>
          )}
          {cfg?.official_invoice.enabled && (
            <fieldset className="stack buyer-box">
              <legend>نوع فاکتور</legend>
              <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
                <label className="row" style={{ gap: 6, alignItems: 'center' }}>
                  <input type="radio" name="buyer" checked={buyerType === 'individual'} onChange={() => setBuyerType('individual')} /> شخص حقیقی
                </label>
                <label className="row" style={{ gap: 6, alignItems: 'center' }}>
                  <input type="radio" name="buyer" checked={buyerType === 'company'} onChange={() => setBuyerType('company')} /> شرکت (فاکتور رسمی)
                </label>
              </div>
              {buyerType === 'company' && (
                <div className="buyer-grid">
                  {BUYER_FIELDS.map(([k, label, req]) => (
                    <div key={k} style={k === 'address' ? { gridColumn: '1 / -1' } : undefined}>
                      <label className="label" htmlFor={`buyer-${k}`}>{label}{req ? ' *' : ''}</label>
                      <input id={`buyer-${k}`} className="input" value={buyer[k] || ''} placeholder={k==='national_id' && profileIdLast4 ? `شناسهٔ ثبت‌شده با پایان ${profileIdLast4}` : undefined}
                        dir={k === 'company_name' || k === 'address' ? undefined : 'ltr'}
                        inputMode={k === 'company_name' || k === 'address' ? undefined : 'numeric'}
                        onChange={(e) => setBuyer({ ...buyer, [k]: e.target.value })} />
                    </div>
                  ))}
                </div>
              )}
            </fieldset>
          )}
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <strong>{extrasOn || multi ? 'مبلغ قابل پرداخت' : 'جمع'}</strong>
            <strong className="price">{formatToman(payable)}</strong>
          </div>
          {ageNeeded && (
            <label className="age-confirm" htmlFor="age-ok">
              <input id="age-ok" type="checkbox" checked={ageOk} onChange={(e) => { setAgeOk(e.target.checked); if (e.target.checked) setBlockMsg(''); }}
                aria-describedby={blockMsg ? 'checkout-block' : undefined} />
              <span>{cfg?.compliance?.age_confirm_text_fa?.trim() || AGE_TEXT_FA}</span>
            </label>
          )}
          {blockMsg && <div id="checkout-block" className="checkout-block" role="alert">{blockMsg}</div>}
          <div className="row">
            <button type="button" className="btn secondary" onClick={() => setStep(2)}>بازگشت</button>
            <button type="button" className="btn lg" onClick={pay} disabled={busy || (!!cart?.checkout_blocked && !quote) || (quote ? quote.status !== 'sent' : !items.length)}>پرداخت</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function CheckoutPage() {
  return (
    <Suspense fallback={<div className="card skeleton" style={{ height: 220 }} />}>
      <CheckoutInner />
    </Suspense>
  );
}
