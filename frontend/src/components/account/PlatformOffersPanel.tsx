'use client';

import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { formatToman } from '@/lib/i18n';

type Offer = { id: number; code: string; title_fa: string; description_fa: string; price_toman: number;
  ends_at: string; remaining_capacity: number | null };
type Purchase = { id: number; offer_title_fa: string; price_toman: number; status: string; created_at: string | null };

const stateFa: Record<string, string> = {
  held: 'رزرو شده', paid: 'پرداخت‌شده، در صف اجرا', fulfilling: 'در حال اجرا',
  fulfilled: 'انجام‌شده', rejected: 'ردشده', refunded: 'بازپرداخت‌شده',
};

export default function PlatformOffersPanel() {
  const [offers, setOffers] = useState<Offer[]>([]);
  const [purchases, setPurchases] = useState<Purchase[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    setError('');
    try {
      const result = await api<{ offers: Offer[]; purchases: Purchase[] }>('/wallet/me/offers');
      setOffers(result.offers || []);
      setPurchases(result.purchases || []);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'پیشنهادها بارگذاری نشدند.'); }
  }, []);

  useEffect(() => { void reload(); }, [reload]);

  async function buy(offer: Offer) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api('/wallet/me/offers/' + offer.id + '/purchase', {
        method: 'POST', headers: { 'Idempotency-Key': 'customer-offer-' + crypto.randomUUID() },
      });
      setNotice('خرید با کیف ثبت شد و برای اجرا ارسال شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'خرید پیشنهاد انجام نشد.'); }
    finally { setBusy(false); }
  }

  return <section className="card stack" aria-labelledby="platform-offers-title">
    <h2 id="platform-offers-title" style={{ margin: 0 }}>خدمات و پیشنهادهای پلتفرم</h2>
    <p className="muted" style={{ margin: 0 }}>خرید از کل موجودی قابل‌خرج کیف انجام می‌شود.</p>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!offers.length ? <p className="muted">پیشنهاد فعالی برای شما نیست.</p> : offers.map((offer) => <article className="card stack" key={offer.id}>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <strong>{offer.title_fa}</strong><b>{formatToman(offer.price_toman)} تومان</b>
      </div>
      {offer.description_fa && <p className="muted" style={{ margin: 0 }}>{offer.description_fa}</p>}
      {offer.remaining_capacity !== null && <p className="muted" style={{ margin: 0 }}>ظرفیت باقی‌مانده: {new Intl.NumberFormat('fa-IR').format(offer.remaining_capacity)}</p>}
      <button className="btn" type="button" disabled={busy} onClick={() => void buy(offer)}>{busy ? 'در حال ثبت…' : 'خرید با کیف پول'}</button>
    </article>)}
    {!!purchases.length && <div className="stack">
      <h3>خریدهای من</h3>
      {purchases.map((item) => <p className="muted" key={item.id}>
        {item.offer_title_fa} · {formatToman(item.price_toman)} تومان · {stateFa[item.status] || item.status}
      </p>)}
    </div>}
  </section>;
}
