'use client';

import { FormEvent, useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useConfirm } from '@/context/ConfirmContext';
import { MoneyInput, NumberInput } from '@/components/ui/NumericInput';

type Holder = 'customer' | 'vendor' | 'creator';
type Offer = {
  id: number; code: string; title_fa: string; description_fa: string; holder_types: Holder[];
  price_toman: number; starts_at: string; ends_at: string; capacity: number | null; sold: number;
  per_holder_limit: number | null; active: boolean;
};
type Purchase = {
  id: number; offer_title_fa: string; holder_type: Holder; holder_id: string;
  price_toman: number; status: string; created_at: string | null;
};

const holderLabels: Record<Holder, string> = { customer: 'مشتری', vendor: 'فروشنده', creator: 'تولیدکننده' };
const statusLabels: Record<string, string> = {
  held: 'رزرو شده', paid: 'پرداخت‌شده، در صف اجرا', fulfilling: 'در حال اجرا',
  fulfilled: 'انجام‌شده', rejected: 'ردشده', refunded: 'بازپرداخت‌شده',
};
const money = (value: number) => new Intl.NumberFormat('fa-IR').format(value) + ' تومان';
const dateFa = (value: string | null) => value ? new Date(value).toLocaleString('fa-IR') : '—';
const toUtc = (value: string) => {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) throw new Error('بازهٔ تاریخ را بررسی کنید.');
  return parsed.toISOString();
};

export default function WalletOffersClient() {
  const confirm = useConfirm();
  const [offers, setOffers] = useState<Offer[]>([]);
  const [queue, setQueue] = useState<Purchase[]>([]);
  const [code, setCode] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [holderTypes, setHolderTypes] = useState<Holder[]>(['customer']);
  const [price, setPrice] = useState('');
  const [startsAt, setStartsAt] = useState('');
  const [endsAt, setEndsAt] = useState('');
  const [capacity, setCapacity] = useState('');
  const [perHolder, setPerHolder] = useState('');
  const [active, setActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const reload = useCallback(async () => {
    setError('');
    try {
      const results = await Promise.all([
        api<{ offers: Offer[] }>('/wallet/admin/platform-offers'),
        api<{ purchases: Purchase[] }>('/wallet/admin/offer-purchases?status=paid&limit=250'),
        api<{ purchases: Purchase[] }>('/wallet/admin/offer-purchases?status=fulfilling&limit=250'),
      ]);
      setOffers(results[0].offers || []);
      setQueue([...(results[1].purchases || []), ...(results[2].purchases || [])].sort((a, b) => b.id - a.id));
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'اطلاعات پیشنهادها بارگذاری نشد.'); }
  }, []);

  useEffect(() => { void reload(); }, [reload]);

  function toggleHolder(type: Holder) {
    setHolderTypes((current) => current.includes(type) ? current.filter((value) => value !== type) : [...current, type]);
  }

  async function createOffer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    try {
      const numeric = (raw: string) => {
        if (!raw.trim()) return null;
        const value = Number(raw);
        if (!Number.isSafeInteger(value) || value <= 0) throw new Error('قیمت و محدودیت‌ها باید عدد صحیح مثبت باشند.');
        return value;
      };
      const priceValue = numeric(price);
      if (priceValue === null) throw new Error('قیمت دستی پیشنهاد را وارد کنید.');
      if (!holderTypes.length) throw new Error('حداقل یک نوع دارنده را انتخاب کنید.');
      const created = await api<Offer>('/wallet/admin/platform-offers', {
        method: 'POST', body: JSON.stringify({
          code: code.trim().toUpperCase(), title_fa: title.trim(), description_fa: description.trim(),
          holder_types: holderTypes, price_toman: priceValue, starts_at: toUtc(startsAt), ends_at: toUtc(endsAt),
          capacity: numeric(capacity), per_holder_limit: numeric(perHolder), fulfillment_type: 'manual',
          fulfillment_config_json: {}, requires_approval: true, active,
        }),
      });
      setNotice('پیشنهاد «' + created.title_fa + '» ثبت شد.');
      setCode(''); setTitle(''); setDescription(''); setPrice(''); setStartsAt(''); setEndsAt('');
      setCapacity(''); setPerHolder(''); setActive(false);
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'ثبت پیشنهاد انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function setOfferActive(offer: Offer) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api('/wallet/admin/platform-offers/' + offer.id + '/active', {
        method: 'PUT', body: JSON.stringify({ active: !offer.active }),
      });
      setNotice(offer.active ? 'پیشنهاد غیرفعال شد.' : 'پیشنهاد فعال شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'تغییر وضعیت انجام نشد.'); }
    finally { setBusy(false); }
  }

  async function decide(purchase: Purchase, action: 'start' | 'fulfill' | 'reject') {
    setBusy(true); setError(''); setNotice('');
    const reasonResult = action === 'reject'
      ? await confirm({ title: 'رد خرید پیشنهاد', reason: 'required', reasonLabel: 'دلیل رد و بازپرداخت', danger: true, confirmLabel: 'رد و بازپرداخت' })
      : '';
    if (action === 'reject' && (typeof reasonResult !== 'string' || reasonResult.trim().length < 3)) { setBusy(false); return; }
    const reason = typeof reasonResult === 'string' ? reasonResult : '';
    try {
      await api('/wallet/admin/offer-purchases/' + purchase.id + '/decision', {
        method: 'PUT',
        headers: { 'Idempotency-Key': 'offer-decision-' + crypto.randomUUID() },
        body: JSON.stringify({ action, reason_fa: reason || '' }),
      });
      setNotice(action === 'reject' ? 'خرید رد و به همان سطل‌های مبدأ بازپرداخت شد.' : 'وضعیت اجرا ثبت شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'ثبت تصمیم انجام نشد.'); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <h1>خدمات و پیشنهادهای پلتفرم</h1>
    <p className="muted">قیمت را مدیر وارد می‌کند. پیشنهاد تازه به‌طور پیش‌فرض غیرفعال است و قیمت آماده‌ای ندارد.</p>
    {error && <p className="card" role="alert">{error}</p>}
    {notice && <p className="card" role="status">{notice}</p>}

    <form className="card stack" onSubmit={(event) => void createOffer(event)}>
      <h2>ساخت پیشنهاد دستی</h2>
      <label className="stack">کد یکتا<input className="input" value={code} onChange={(event) => setCode(event.target.value)} required maxLength={64} /></label>
      <label className="stack">عنوان<input className="input" value={title} onChange={(event) => setTitle(event.target.value)} required maxLength={180} /></label>
      <label className="stack">توضیح<textarea className="input" value={description} onChange={(event) => setDescription(event.target.value)} maxLength={4000} /></label>
      <fieldset className="stack"><legend>مخاطب</legend>{(Object.keys(holderLabels) as Holder[]).map((type) =>
        <label key={type}><input type="checkbox" checked={holderTypes.includes(type)} onChange={() => toggleHolder(type)} /> {holderLabels[type]}</label>)}</fieldset>
      <label className="stack">قیمت (تومان)<MoneyInput ariaLabel="قیمت پیشنهاد به تومان" min={1} value={price ? Number(price) : null} onChange={(value) => setPrice(value === null ? '' : String(value))} required /></label>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <label className="stack">شروع (زمان محلی)<input className="input" type="datetime-local" value={startsAt} onChange={(event) => setStartsAt(event.target.value)} required /></label>
        <label className="stack">پایان (زمان محلی)<input className="input" type="datetime-local" value={endsAt} onChange={(event) => setEndsAt(event.target.value)} required /></label>
      </div>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <label className="stack">ظرفیت کلی، خالی = بدون سقف<NumberInput ariaLabel="ظرفیت کلی پیشنهاد" min={1} value={capacity ? Number(capacity) : null} onChange={(value) => setCapacity(value === null ? '' : String(value))} /></label>
        <label className="stack">سقف هر دارنده، خالی = بدون سقف<NumberInput ariaLabel="سقف خرید هر دارنده" min={1} value={perHolder ? Number(perHolder) : null} onChange={(value) => setPerHolder(value === null ? '' : String(value))} /></label>
      </div>
      <label><input type="checkbox" checked={active} onChange={(event) => setActive(event.target.checked)} /> فعال شود</label>
      <button className="btn" disabled={busy || !holderTypes.length}>{busy ? 'در حال ثبت…' : 'ثبت پیشنهاد'}</button>
    </form>

    <div className="card stack">
      <h2>فهرست پیشنهادها</h2>
      {!offers.length ? <p className="muted">هنوز پیشنهادی ثبت نشده است.</p> : offers.map((offer) => <article className="card stack" key={offer.id}>
        <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <strong>{offer.title_fa} · {offer.code}</strong><b>{money(offer.price_toman)}</b>
        </div>
        <p className="muted">{offer.description_fa || 'بدون توضیح'} · مخاطب: {offer.holder_types.map((x) => holderLabels[x]).join('، ')}</p>
        <p className="muted">{dateFa(offer.starts_at)} تا {dateFa(offer.ends_at)} · ظرفیت: {offer.capacity ?? 'بدون سقف'} · فروش: {offer.sold}</p>
        <button className="btn" type="button" disabled={busy} onClick={() => void setOfferActive(offer)}>{offer.active ? 'غیرفعال‌کردن' : 'فعال‌کردن'}</button>
      </article>)}
    </div>

    <div className="card stack">
      <h2>صف اجرای دستی</h2>
      {!queue.length ? <p className="muted">خریدی در صف اجرا نیست.</p> : queue.map((purchase) => <article className="card stack" key={purchase.id}>
        <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <strong>#{new Intl.NumberFormat('fa-IR').format(purchase.id)} · {purchase.offer_title_fa}</strong><b>{money(purchase.price_toman)}</b>
        </div>
        <p className="muted">{holderLabels[purchase.holder_type]} {purchase.holder_id} · {dateFa(purchase.created_at)} · {statusLabels[purchase.status] || purchase.status}</p>
        {purchase.status === 'paid' && <button className="btn" type="button" disabled={busy} onClick={() => void decide(purchase, 'start')}>شروع اجرا</button>}
        {['paid', 'fulfilling'].includes(purchase.status) && <button className="btn" type="button" disabled={busy} onClick={() => void decide(purchase, 'fulfill')}>انجام شد</button>}
        <button className="btn secondary" type="button" disabled={busy} onClick={() => void decide(purchase, 'reject')}>رد و بازپرداخت به سطل‌های مبدأ</button>
      </article>)}
    </div>
  </section>;
}
