'use client';
import { createContext, useCallback, useContext, useMemo, useState, ReactNode } from 'react';

type CartUI = {
  open: boolean;
  setOpen: (v: boolean) => void;
  flyFrom: (el: HTMLElement | null) => void;
  flyKey: number;
};

const Ctx = createContext<CartUI | null>(null);

export function CartUIProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [flyKey, setFlyKey] = useState(0);
  const flyFrom = useCallback((el: HTMLElement | null) => {
    if (typeof window === 'undefined') return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setOpen(true);
      return;
    }
    if (!el) { setOpen(true); return; }
    const cart = document.querySelector('[data-cart-target]') as HTMLElement | null;
    const r1 = el.getBoundingClientRect();
    const r2 = cart?.getBoundingClientRect();
    const ghost = document.createElement('div');
    ghost.className = 'fly-cart-ghost';
    ghost.style.left = `${r1.left + r1.width / 2}px`;
    ghost.style.top = `${r1.top + r1.height / 2}px`;
    document.body.appendChild(ghost);
    requestAnimationFrame(() => {
      if (r2) {
        ghost.style.left = `${r2.left + r2.width / 2}px`;
        ghost.style.top = `${r2.top + r2.height / 2}px`;
        ghost.style.transform = 'scale(0.2)';
        ghost.style.opacity = '0.2';
      }
    });
    setTimeout(() => { ghost.remove(); setOpen(true); setFlyKey((k) => k + 1); }, 520);
  }, []);
  const v = useMemo(() => ({ open, setOpen, flyFrom, flyKey }), [open, flyFrom, flyKey]);
  return <Ctx.Provider value={v}>{children}</Ctx.Provider>;
}

export function useCartUI() {
  const c = useContext(Ctx);
  if (!c) throw new Error('CartUIProvider missing');
  return c;
}
