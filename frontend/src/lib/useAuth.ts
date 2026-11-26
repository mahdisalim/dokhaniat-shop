import { useEffect, useState } from 'react';
import { useSyncExternalStore } from 'react';
import { useRouter } from 'next/navigation';
import { loadAuth, subscribeAuth, validateSession, TokenBundle } from '@/lib/api';
import { loginRequiredPath } from '@/lib/loginRequired';

/** Live auth token bundle; updates immediately after login/logout in this tab and others. */
export function useAuth(): TokenBundle | null {
  return useSyncExternalStore(subscribeAuth, loadAuth, () => null);
}

/** Validate the session (refresh + /auth/me). If it is dead, redirect to /login-required. */
export function useRequireAuth(next: string, reason: string): boolean {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const session = await validateSession();
      if (cancelled) return;
      if (!session) {
        router.replace(loginRequiredPath(next, reason));
        return;
      }
      setReady(true);
    })();
    return () => { cancelled = true; };
  }, [router, next, reason]);
  return ready;
}
