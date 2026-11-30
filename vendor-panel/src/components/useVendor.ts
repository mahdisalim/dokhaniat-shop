'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError, getAuth, Profile, vapi } from '@/lib/api';

export type VendorState = { loading: boolean; profile: Profile | null; error: string; reload: () => void };

/** Loads the vendor profile; redirects to login (no session), the application form (no profile) or the onboarding wizard (not approved). */
export function useVendor(opts: { needApproved?: boolean } = {}): VendorState {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    if (!getAuth()) { router.replace('/login'); return; }
    setLoading(true);
    try {
      const p = await vapi<Profile>('/me');
      if (opts.needApproved && p.status !== 'approved') {
        setProfile(null);
        router.replace('/onboarding');
        return;
      }
      setProfile(p);
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 401) router.replace('/login');
      else if (err.status === 404) router.replace('/apply');
      else setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [router, opts.needApproved]);
  useEffect(() => { load(); }, [load]);
  return { loading, profile, error, reload: load };
}
