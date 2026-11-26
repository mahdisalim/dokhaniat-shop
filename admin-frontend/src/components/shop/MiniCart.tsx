'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { api, loadAuth } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useCartUI } from '@/context/CartUIContext';

type Item = { id: number; product_id: number; name_fa: string; unit_price_toman: number; qty: number };
type Cart = { items: Item[]; total_toman: number };

export default function MiniCart() {
  const { open, setOpen, flyKey } = useCartUI();
  const [cart, setCart] = useState<Cart | null>(null);

  useEffect(() => {
    if (!open && !flyKey) return;
    const a = loadAuth();
    if (!a) { setCart(null); return; }
    api<Cart>('/orders/cart').then(setCart).catch(() => setCart(null));
  }, [open, flyKey]);

  return (
    <>
      <div className={`mini-cart-backdrop ${open ? 'show' : ''}`} onClick={() => setOpen(false)} aria-hidden={!open} />
      <aside className={`mini-cart ${open ? 'open' : ''}`} aria-hidden={!open} aria-label="سبد خرید">
        <div className="mini-cart-head row" style={{ justifyContent: 'space-between' }}>
          <strong>سبد خرید</strong>
          <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>بستن</button>
        </div>
        <div className="mini-cart-body stack">
          {!loadAuth() && <p className="muted">برای مشاهده سبد وارد شوید.</p>}
          {cart && cart.items.length === 0 && <p className="muted">سبد خالی است.</p>}
          {cart?.items.map((it) => (
            <div key={it.id} className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
              <div>
                <div>{it.name_fa}</div>
                <div className="muted" style={{ fontSize: 13 }}>{it.qty} × {formatToman(it.unit_price_toman)}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="mini-cart-foot stack">
          {cart && <div className="row" style={{ justifyContent: 'space-between' }}><span>جمع</span><strong>{formatToman(cart.total_toman)}</strong></div>}
          <Link className="btn" href="/cart" onClick={() => setOpen(false)}>مشاهده سبد</Link>
          <Link className="btn secondary" href="/checkout" onClick={() => setOpen(false)}>تسویه حساب</Link>
        </div>
      </aside>
    </>
  );
}
