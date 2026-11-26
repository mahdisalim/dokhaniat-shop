'use client';
import { isSuperAdmin } from '@/lib/roles';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { loadAuth, TokenBundle } from '@/lib/api';

/** Redirects to /login unless role=admin. Returns auth once ready. */
export function useRequireAdmin(): { auth: TokenBundle | null; ready: boolean } {
  const router = useRouter();
  const [auth, setAuth] = useState<TokenBundle | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const a = loadAuth();
    if (!a || !isSuperAdmin(a.role)) {
      router.replace('/login');
      return;
    }
    setAuth(a);
    setReady(true);
  }, [router]);

  return { auth, ready };
}
