'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

/** Old #guides / #downloads anchors now live on the FAQ page. */
export default function SupportHashRedirect() {
  const router = useRouter();
  useEffect(() => {
    const hash = window.location.hash.replace('#', '');
    if (['guides', 'downloads', 'guide', 'download'].includes(hash)) router.replace('/faq');
  }, [router]);
  return null;
}
