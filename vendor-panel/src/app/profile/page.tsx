'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Loading } from '@/components/States';

/** Store details now live in the onboarding wizard (store / operations steps stay editable after approval). */
export default function ProfilePage() {
  const router = useRouter();
  useEffect(() => { router.replace('/onboarding?step=store'); }, [router]);
  return <Loading />;
}
