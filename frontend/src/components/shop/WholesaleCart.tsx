'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api, loadAuth } from '@/lib/api';
import { changeBuyMode } from '@/lib/buyMode';
import { formatToman } from '@/lib/i18n';
import { loginRequiredPath } from '@/lib/loginRequired';
import { PACK_LABEL } from '@/components/shop/WholesaleOffers';
import { NumberInput } from '@/components/ui/NumericInput';

type Line = {
  product_id: number; name_fa: string; qty: number; pack_unit: string; units_per_pack: number;
  unit_price_toman: number; old_price_toman?: number | null; unavailable: boolean; min_order_qty: number;
  vendor_id: number | null; vendor_name_fa: string; problem?: { code: string; message_fa: string };
};
type Cart = {
  items: Line[]; item_count: number; total_toman: number; checkout_blocked: boolean;
  seller_totals: { vendor_id: number; subtotal_toman: number; minimum_toman: number }[];
};

export default function WholesaleCart() {
  const [data, setData] = useState<Cart | null>(null);
  const [error, setError] = useState('');
  const [guest, setGuest] = useState(false);
  const [busy, setBusy] = useState(false);
  const [qtyByProduct, setQtyByProduct] = useState<Record<number, number>>({});

  function load() {
    setError('');
    if (!loadAuth()) { setGuest(true); return; }
    api<Cart>('/orders/cart?channel=wholesale').then(setData).catch((err: Error) => setError(err.message));
  }
  useEffect(load, []);

  async function change(product: number, qty?: number) {
    setBusy(true);
    setError('');
    try {
      const updated = await api<Cart>(`/orders/cart/items/${product}?channel=wholesale`, qty == null
        ? { method: 'DELETE' }
        : { method: 'PATCH', body: JSON.stringify({ qty }) });
      setData(updated);
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  if (guest) return <Link className="btn" href={loginRequiredPath('/cart?channel=wholesale', 'checkout')}>ورود یا ثبت‌نام</Link>;
  const vendors = Array.from(new Set(data?.items.map((item) => item.vendor_id)));
  return <section className="stack">
    <h1>سبد عمدهٔ شما</h1>
    {error && <div role="alert">{error} <button className="btn secondary" onClick={load}>تلاش دوباره</button></div>}
    {!data && !error && <div className="card skeleton" style={{ height: 160 }} />}
    {data?.items.length === 0 && <div className="card stack">
      <p>سبد عمدهٔ شما خالی است</p>
      <Link href="/shop" className="btn" onClick={() => changeBuyMode('wholesale')}>مشاهدهٔ کالاهای عمده</Link>
    </div>}
    {vendors.map((id) => {
      const lines = data?.items.filter((item) => item.vendor_id === id) || [];
      const totals = data?.seller_totals.find((total) => total.vendor_id === id);
      return <article className="card stack" key={id ?? 'unavailable'}>
        <h2>{lines[0]?.vendor_name_fa || 'کالاهای غیرفعال'}</h2>
        {lines.map((item) => {
          const label = PACK_LABEL[item.pack_unit] || PACK_LABEL.piece;
          return <div key={item.product_id} className="stack">
            <Link href={`/product/${item.product_id}`}>{item.name_fa}</Link>
            <p>{item.qty.toLocaleString('fa-IR')} {label} · {(item.qty * item.units_per_pack).toLocaleString('fa-IR')} عدد</p>
            {item.unavailable ? <p role="status">{item.problem?.message_fa || 'دیگر فعال نیست'}</p> :
              <p>{formatToman(item.unit_price_toman)} تومان / {label}
                {item.old_price_toman != null && <small> · قیمت قبلی {formatToman(item.old_price_toman)} تومان</small>}</p>}
            <div className="row">
              {(item.problem?.code === 'below_moq' || !item.unavailable) && <form className="row"
                onSubmit={(event) => {
                  event.preventDefault();
                  const qty = qtyByProduct[item.product_id] ?? Math.max(item.qty, item.min_order_qty);
                  if (Number.isSafeInteger(qty)) void change(item.product_id, qty);
                }}>
                <label className="row">تعداد {label}
                  <NumberInput name="qty" aria-label={`تعداد ${label}`} min={item.min_order_qty}
                    value={qtyByProduct[item.product_id] ?? Math.max(item.qty, item.min_order_qty)}
                    onValueChange={(value) => setQtyByProduct((current) => ({ ...current, [item.product_id]: value ?? 0 }))} required />
                </label>
                <button className="btn secondary sm" disabled={busy}>به‌روزرسانی</button>
              </form>}
              <button className="btn ghost sm" disabled={busy} onClick={() => void change(item.product_id)}>حذف</button>
            </div>
          </div>;
        })}
        {totals && totals.subtotal_toman < totals.minimum_toman && <p role="status">
          {formatToman(totals.minimum_toman - totals.subtotal_toman)} تومان دیگر از این فروشنده تا حداقل سفارش
        </p>}
      </article>;
    })}
    {!!data?.items.length && <div className="card row">
      <strong>{formatToman(data.total_toman)} تومان</strong>
      {data.checkout_blocked ? <button className="btn" disabled>ادامهٔ خرید</button>
        : <Link className="btn" href="/checkout?channel=wholesale">ادامهٔ خرید</Link>}
    </div>}
  </section>;
}
