'use client';

import { useCallback, useEffect, useState } from 'react';
import { vapi, toman } from '@/lib/api';

type Offer = { id: number; code: string; title_fa: string; description_fa: string; price_toman: number;
  remaining_capacity: number | null };
type Purchase = { id: number; offer_title_fa: string; price_toman: number; status: string };
const stateFa: Record<string, string> = { paid: 'در صف اجرا', fulfilling: 'در حال اجرا', fulfilled: 'انجام‌شده', refunded: 'بازپرداخت‌شده' };

export default function PlatformOffersPanel() {
  const [offers, setOffers] = useState<Offer[]>([]);
  const [purchases, setPurchases] = useState<Purchase[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    setError('');
    try {
      const result = await vapi<{ offers: Offer[]; purchases: Purchase[] }>('/finance/platform-offers');
      setOffers(result.offers || []);
      setPurchases(result.purchases || []);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'پیشنهادها بارگذاری نشدند.'); }
  }, []);

  useEffect(() => { void reload(); }, [reload]);

  async function buy(offer: Offer) {
    setBusy(true); setError(''); setNotice('');
    try {
      await vapi('/finance/platform-offers/' + offer.id + '/purchase', {
        method: 'POST', headers: { 'Idempotency-Key': 'vendor-offer-' + crypto.randomUUID() },
      });
      setNotice('خرید با کیف ثبت شد و برای اجرا ارسال شد.');
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'خرید پیشنهاد انجام نشد.'); }
    finally { setBusy(false); }
  }

  return <section className="card stack" aria-labelledby="vendor-platform-offers">
    <h2 id="vendor-platform-offers">خدمات و پیشنهادهای پلتفرم</h2>
    <p className="muted">خرید از کل موجودی قابل‌خرج کیف انجام می‌شود.</p>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!offers.length ? <p className="muted">پیشنهاد فعالی برای فروشگاه شما نیست.</p> : offers.map((offer) => <article className="card stack" key={offer.id}>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <strong>{offer.title_fa}</strong><b>{toman(offer.price_toman)}</b>
      </div>
      {offer.description_fa && <p className="muted">{offer.description_fa}</p>}
      {offer.remaining_capacity !== null && <p className="muted">ظرفیت باقی‌مانده: {new Intl.NumberFormat('fa-IR').format(offer.remaining_capacity)}</p>}
      <button className="btn" type="button" disabled={busy} onClick={() => void buy(offer)}>{busy ? 'در حال ثبت…' : 'خرید با کیف پول'}</button>
    </article>)}
    {!!purchases.length && <div className="stack">
      <h3>خریدهای کیف پول</h3>
      {purchases.map((item) => <p className="muted" key={item.id}>
        {item.offer_title_fa} · {toman(item.price_toman)} · {stateFa[item.status] || item.status}
      </p>)}
    </div>}
  </section>;
}
