'use client';

import { useSyncExternalStore } from 'react';
import { FEATURES } from '@/lib/features';

export type BuyMode = 'retail' | 'wholesale';
const eventName = 'buy-mode-changed';
const retail = (): BuyMode => 'retail';

export function getMode(): BuyMode {
  if (!FEATURES.wholesale) return 'retail';
  return localStorage.getItem('buy_mode') === 'wholesale' ? 'wholesale' : 'retail';
}

function subscribe(fn: () => void) {
  window.addEventListener(eventName, fn);
  window.addEventListener('storage', fn);
  return () => {
    window.removeEventListener(eventName, fn);
    window.removeEventListener('storage', fn);
  };
}

export function changeBuyMode(mode: BuyMode) {
  if (!FEATURES.wholesale) return;
  localStorage.setItem('buy_mode', mode);
  document.cookie = `buy_mode=${mode}; Path=/; Max-Age=31536000; SameSite=Lax`;
  window.dispatchEvent(new Event(eventName));
}

export function useBuyMode() {
  return useSyncExternalStore(subscribe, getMode, retail);
}
