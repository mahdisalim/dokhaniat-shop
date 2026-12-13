'use client';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { api, ensureAccessToken } from '@/lib/api';
import { formatToman } from '@/lib/i18n';
import { useCartUI } from '@/context/CartUIContext';
import { useBuyMode } from '@/lib/buyMode';

type Item = { id: number; product_id: number; name_fa: string; unit_price_toman: number; qty: number; unavailable?: boolean; old_price_toman?: number | null };
type Cart = { items: Item[]; total_toman: number; item_count?: number; checkout_blocked?: boolean };

export default function MiniCart() {
  const { open, setOpen, flyKey } = useCartUI();
  const buyMode = useBuyMode();
  const channelQuery = buyMode === 'wholesale' ? '?channel=wholesale' : '';
  const [cart, setCart] = useState<Cart | null>(null);
  const asideRef = useRef<HTMLElement | null>(null);
  // Read auth after mount only (reading localStorage during render breaks SSR hydration).
  const [authed, setAuthed] = useState<boolean | null>(null);
  useEffect(() => { ensureAccessToken().then((tok) => setAuthed(!!tok)); }, [open]);

  useEffect(() => {
    if (!open && !flyKey) return;
    let cancelled = false;
    setCart(null);
    (async () => {
      const a = await ensureAccessToken();
      if (cancelled) return;
      if (!a) { setCart(null); setAuthed(false); return; }
      api<Cart>(`/orders/cart${channelQuery}`).then((c) => { if (!cancelled) setCart(c); }).catch(() => { if (!cancelled) setCart(null); });
    })();
    return () => { cancelled = true; };
  }, [open, flyKey, channelQuery]);

  useEffect(() => {
    const el = asideRef.current;
    if (!el) return;
    // Keep focusables out of a11y tree when drawer is closed (aria-hidden + inert).
    try { (el as HTMLElement & { inert: boolean }).inert = !open; } catch { /* older engines */ }
  }, [open]);

  return (
    <>
      <div className={`mini-cart-backdrop ${open ? 'show' : ''}`} onClick={() => setOpen(false)} aria-hidden={!open} />
      <aside
        ref={asideRef as any}
        className={`mini-cart ${open ? 'open' : ''}`}
        aria-hidden={!open}
        aria-label="سبد خرید"
      >
        <div className="mini-cart-head row" style={{ justifyContent: 'space-between' }}>
          <strong>سبد خرید</strong>
          <button type="button" className="btn ghost sm" onClick={() => setOpen(false)} tabIndex={open ? 0 : -1}>بستن</button>
        </div>
        <div className="mini-cart-body stack">
          {authed === false && <p className="muted">برای مشاهده سبد وارد شوید.</p>}
          {cart && cart.items.length === 0 && <p className="muted">سبد خالی است.</p>}
          {cart?.items.map((it) => (
            <div key={it.id} className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
              <div>
                <div>{it.name_fa}{it.unavailable ? <span className="badge stock out" style={{ marginInlineStart: 6 }}>ناموجود</span> : null}</div>
                <div className="muted" style={{ fontSize: 13 }}>{it.qty} × {formatToman(it.unit_price_toman)}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="mini-cart-foot stack">
          {cart && <div className="row" style={{ justifyContent: 'space-between' }}><span>جمع</span><strong>{formatToman(cart.total_toman)}</strong></div>}
          <Link className="btn" href={`/cart${channelQuery}`} onClick={() => setOpen(false)} tabIndex={open ? 0 : -1}>مشاهده سبد</Link>
          <Link className="btn secondary" href={`/checkout${channelQuery}`} onClick={() => setOpen(false)} tabIndex={open ? 0 : -1}>تسویه حساب</Link>
        </div>
      </aside>
    </>
  );
}
