'use client';

import { useParams } from 'next/navigation';
import HookahBuilderClient from '@/components/shop/HookahBuilderClient';

export default function SharedHookahBuildPage() {
  const params = useParams<{ code: string }>();
  return <HookahBuilderClient code={params.code} />;
}
