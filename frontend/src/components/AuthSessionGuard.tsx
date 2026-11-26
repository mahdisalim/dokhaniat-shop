'use client';
import { useEffect } from 'react';
import { validateSession } from '@/lib/api';

/** Validates stored auth on load and whenever the tab is focused, so a stale
 *  localStorage bundle cannot keep the header looking signed-in. */
export default function AuthSessionGuard() {
  useEffect(() => {
    validateSession();
    const onVis = () => {
      if (document.visibilityState === 'visible') validateSession();
    };
    const onFocus = () => { validateSession(); };
    document.addEventListener('visibilitychange', onVis);
    window.addEventListener('focus', onFocus);
    return () => {
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('focus', onFocus);
    };
  }, []);
  return null;
}
